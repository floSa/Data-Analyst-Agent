"""Une question à plusieurs calculs, posée étape par étape (`orchestrator/etapes`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.agent import RetrievalResult
from data_analyst_agent.agents.retrieval.catalog import Catalog, FileSource
from data_analyst_agent.agents.retrieval.sql import QueryResult
from data_analyst_agent.config import Settings
from data_analyst_agent.orchestrator.etapes import (
    EtapeFaite,
    a_reprendre,
    decouper,
    deja_etabli,
    rediger,
)
from data_analyst_agent.orchestrator.graph import Orchestrator
from data_analyst_agent.orchestrator.plan import Plan
from helpers.scripted_llm import PLANNER, RETRIEVAL, ScriptedLLM, plan_response
from helpers.scripted_llm import text as texte
from helpers.scripted_llm import tool_call as appel

# --- le découpage ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "etapes"),
    [
        (
            "Quel lecteur emprunte le plus, et quel genre préfère-t-il ?",
            ["Quel lecteur emprunte le plus ?", "Quel genre préfère-t-il ?"],
        ),
        (
            "Quelle salle est la plus fréquentée et ses visites durent-elles plus que la moyenne ?",
            [
                "Quelle salle est la plus fréquentée ?",
                "Ses visites durent-elles plus que la moyenne ?",
            ],
        ),
        (
            "Parmi nos dix livres les plus lus, lequel est le plus ancien ?",
            ["Quels sont nos dix livres les plus lus ?", "Lequel est le plus ancien ?"],
        ),
        (
            "En 2025, quel lecteur vient le plus ? Et à quel rang est-il en 2024 ?",
            ["En 2025, quel lecteur vient le plus ?", "À quel rang est-il en 2024 ?"],
        ),
    ],
)
def test_les_etapes_sont_les_mots_de_l_utilisateur(question, etapes):
    assert decouper(question) == etapes


@pytest.mark.parametrize(
    "question",
    [
        "Quel livre est le plus emprunté en 2025 ? Donne son code et le nombre d'emprunts.",
        "Quels sont les livres qui coûtent plus de 100 € et qui sortent le moins ?",
        "Donne le nombre de prêts et la durée moyenne par salle",
        "Quel est le nombre de prêts par mois, par salle et par genre ?",
        "Où et quand ?",
        "Fais un graphique des prêts par salle, et quel est le total ?",
        "",
    ],
)
def test_une_question_simple_n_est_pas_decoupee(question):
    assert decouper(question) == []


def test_au_dela_de_quatre_etapes_la_question_reste_entiere():
    assert decouper(", ".join(["combien de livres a-t-on"] * 5)) == []


# --- ce qu'une étape reçoit des précédentes ----------------------------------------


def _faite(question: str, colonnes: list[str], lignes: list[list], **autres) -> EtapeFaite:
    resultat = RetrievalResult(
        summary=autres.pop("summary", "voilà"),
        result=QueryResult(columns=colonnes, rows=lignes),
        tools_used=["run_sql"],
        **autres,
    )
    return EtapeFaite(question=question, resultat=resultat)


def test_l_etape_suivante_recoit_la_phrase_et_le_tableau():
    faite = _faite("Quel mois ?", ["mois"], [["2025-09-01"]], summary="Septembre 2025.")
    recu = deja_etabli("la question entière", "Combien ce mois-là ?", [faite])
    assert "la question entière" in recu
    assert "Septembre 2025." in recu
    assert "2025-09-01" in recu
    assert deja_etabli("la question entière", "Quel mois ?", []) == ""


@pytest.mark.parametrize(
    ("etape", "forme"),
    [
        ("Quelle part font-ils ?", "Une part"),
        ("À quel rang est-il ?", "Un rang"),
        ("Dépasse-t-il la moyenne ?", "comparer"),
    ],
)
def test_seule_la_forme_utile_est_donnee(etape, forme):
    faite = _faite("Qui ?", ["nom"], [["Ana"]])
    recu = deja_etabli("q", etape, [faite])
    assert forme in recu
    assert sum(f in recu for f in ("Une part", "Un rang", "comparer")) == 1


def test_les_valeurs_a_reprendre_sont_les_noms_de_la_premiere_ligne():
    lignes = [["E-LIL", "Lille", 841, "2025-01-02T00:00:00"], ["E-LYO", "Lyon", 753, "x"]]
    colonnes = ["code", "ville", "sorties", "jour"]
    assert a_reprendre([_faite("Quel entrepôt ?", colonnes, lignes)]) == ["E-LIL", "Lille"]
    assert a_reprendre([_faite("Dans quel entrepôt ?", colonnes, lignes)]) == ["E-LIL", "Lille"]
    # Plusieurs éléments établis : la suite peut les reprendre sans en nommer aucun.
    assert a_reprendre([_faite("Quels entrepôts ?", colonnes, lignes)]) == []
    assert a_reprendre([]) == []


def test_la_redaction_montre_ce_qui_manque():
    muette = EtapeFaite(question="Et sa marge ?", resultat=RetrievalResult(summary="42 %"))
    dit = rediger([_faite("Qui ?", ["nom"], [["Ana"]]), muette], ["Qui ?", "Et sa marge ?", "Où ?"])
    assert "**1. Qui ?**\n\nvoilà" in dit
    assert "42 %" not in dit  # réponse donnée sans avoir regardé la source
    assert "je ne peux pas répondre à la suite — « Où ? »" in dit
    vide = _faite("Qui en 2024 ?", ["nom"], [], summary="C'est Ana.")
    assert "C'est Ana" not in rediger([vide], ["Qui en 2024 ?"])
    suspecte = _faite("Qui ?", ["nom"], [["Ana"]], avertissement="Le chiffre peut être faux.")
    assert "Le chiffre peut être faux." in rediger([suspecte], ["Qui ?"])


# --- le tour entier ----------------------------------------------------------------

QUESTION = "Quel sexe est le plus présent, et combien sont en première classe ?"
PREMIERE = "SELECT sexe, count(*) AS n FROM mini GROUP BY sexe ORDER BY n DESC LIMIT 1"
SANS_REPRISE = "SELECT count(*) AS n FROM mini WHERE classe = 1"
JUSTE = "SELECT count(*) AS n FROM mini WHERE classe = 1 AND sexe = 'F'"


def sql(requete: str):
    return appel("run_sql", {"query": requete})


@pytest.fixture
def poser(tmp_path: Path):
    source = tmp_path / "mini.csv"
    source.write_text("sexe,classe\nF,1\nF,2\nF,1\nM,1\n", encoding="utf-8")

    def _poser(reponses: list, *, capacite: str = "query", limite: int = 10):
        llm = ScriptedLLM()
        llm.script(PLANNER, [plan_response(Plan(capability=capacite, source="mini"))] * 2)
        llm.script(RETRIEVAL, reponses)
        agent = Orchestrator(
            settings=Settings(
                _env_file=None, workspace_dir=tmp_path / "ws", retrieval_request_limit=limite
            ),
            model=llm.model(),
            catalog=Catalog(sources=[FileSource(name="mini", path=source)]),
            registry=Registry(entries=[], base_dir=tmp_path),
        )
        reponse = agent.ask(QUESTION, conversation_id="fil", source_de_travail="mini")
        return reponse, llm

    return _poser


@pytest.mark.parametrize("capacite", ["query", "analyze"])
def test_chaque_etape_a_sa_requete_sa_phrase_et_son_tableau(poser, capacite):
    reponse, llm = poser(
        [sql(PREMIERE), texte("Les femmes, 3."), sql(JUSTE), texte("2 en première.")],
        capacite=capacite,
    )
    assert "Les femmes, 3." in reponse.answer
    assert "2 en première." in reponse.answer
    assert [json.loads(a.data)["rows"] for a in reponse.artifacts] == [[["F", 3]], [[2]]]
    assert "Les femmes, 3." in "\n".join(llm.prompts_for(RETRIEVAL))
    detail = next(s.detail for s in reponse.trace if s.node == "retrieval")
    assert PREMIERE in detail
    assert JUSTE in detail


def test_l_etape_qui_oublie_la_precedente_est_renvoyee(poser):
    """Le défaut mesuré : la seconde requête portait sur tout le monde."""
    reponse, _ = poser(
        [
            *(sql(PREMIERE), texte("Les femmes, 3.")),
            *(sql(SANS_REPRISE), texte("3 en première.")),
            *(sql(JUSTE), texte("2 en première.")),
        ]
    )
    assert "2 en première." in reponse.answer
    assert "3 en première." not in reponse.answer
    assert "Avertissement" not in reponse.answer


def test_l_etape_qui_insiste_est_servie_avec_l_avertissement(poser):
    reponse, _ = poser(
        [
            *(sql(PREMIERE), texte("Les femmes, 3.")),
            *(sql(SANS_REPRISE), texte("3 en première."), texte("3 en première.")),
        ]
    )
    assert "ne reprend pas `F`" in reponse.answer


def test_sans_resultat_on_s_arrete(poser):
    reponse, _ = poser([sql("SELECT sexe FROM mini WHERE classe = 9"), texte("C'est M.")])
    assert "Aucune donnée ne correspond" in reponse.answer
    assert "Je m'arrête ici" in reponse.answer
    assert "C'est M." not in reponse.answer


def test_une_seconde_etape_au_plafond_garde_la_premiere(poser):
    fausse = sql("SELECT inconnue FROM mini")
    reponse, _ = poser([sql(PREMIERE), texte("Les femmes, 3."), fausse, fausse], limite=2)
    assert "Les femmes, 3." in reponse.answer
    assert "n'a pas abouti" in reponse.answer
    assert reponse.error is None

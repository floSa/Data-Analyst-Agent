"""Un chiffre calculé sur une table coupée s'annonce partiel AVANT d'être donné.

Cas d'origine : `heures-rouen` (docs/petit-ou-gros-modele.md). Le tour croise deux
sources, `exploitation_sessions` est recopiée à 10 000 lignes sur 48 000, et la moyenne
rendue (88,36 heures au lieu de 17,92) ouvrait la réponse comme un fait. La coupe n'était
dite qu'en dernier, dans les mots d'un réglage, exactement comme lorsqu'elle ne touche
pas le calcul. Aucun modèle ici : les requêtes et les phrases sont écrites d'avance.
"""

from pathlib import Path

import pytest
from test_analyse_source_sql import base_sql, orchestrateur, registry  # noqa: F401

from data_analyst_agent.agents.retrieval.catalog import Catalog, FileSource
from data_analyst_agent.config import Settings
from data_analyst_agent.orchestrator.graph import Orchestrator
from data_analyst_agent.orchestrator.plan import Plan
from data_analyst_agent.orchestrator.workspace import ConversationWorkspace
from helpers.scripted_llm import (
    ANALYSIS,
    PLANNER,
    RAPPEL,
    RETRIEVAL,
    SYNTHESIS,
    ScriptedLLM,
    plan_response,
    text,
    tool_call,
)

PARTIEL = "Avertissement sur ce résultat : il est partiel."


def croise(tmp_path: Path, registry, sql: str, phrase: str, *, plafond: int = 2, **ask):  # noqa: F811
    """`exploitation` (4 sessions) et `referentiel` (1 station), croisées, table coupée à 2."""
    sessions, stations = tmp_path / "sessions.csv", tmp_path / "stations.csv"
    sessions.write_text("station_id,heures\n1,10\n1,20\n1,60\n1,70\n", encoding="utf-8")
    stations.write_text("id,ville\n1,Rouen\n", encoding="utf-8")
    llm = (
        ScriptedLLM()
        .script(
            PLANNER, [plan_response(Plan(capability="query", source="exploitation, referentiel"))]
        )
        .script(RETRIEVAL, [tool_call("run_sql", {"query": sql}), text(phrase)])
    )
    orch = Orchestrator(
        model=llm.model(),
        catalog=Catalog(
            sources=[
                FileSource(name="exploitation", path=sessions),
                FileSource(name="referentiel", path=stations),
            ]
        ),
        registry=registry,
        settings=Settings(
            _env_file=None, crossing_table_max_rows=plafond, workspace_dir=tmp_path / "fils"
        ),
    )
    return orch.ask("Combien d'heures en moyenne à Rouen ?", **ask)


MOYENNE = "SELECT AVG(heures) AS moyenne FROM exploitation_sessions"


@pytest.mark.parametrize(
    "sql",
    [
        MOYENNE,
        "SELECT SUM(heures) AS total FROM exploitation_sessions",
        "SELECT COUNT(*) AS nombre FROM Exploitation_Sessions",
        'SELECT MAX(s.heures) AS m FROM "exploitation_sessions" s '
        "JOIN referentiel_stations t ON t.id = s.station_id",
    ],
)
def test_un_agregat_sur_une_table_coupee_s_annonce_partiel_en_tete(
    tmp_path,
    registry,  # noqa: F811
    sql,
):
    reponse = croise(tmp_path, registry, sql, "La moyenne est de 15 heures.")

    assert reponse.error is None
    assert reponse.answer.startswith(PARTIEL)
    assert "`exploitation_sessions`" in reponse.answer.split("\n\n")[0]
    assert "15 heures" in reponse.answer  # le chiffre reste, derrière sa réserve
    assert "DAA_CROSSING_TABLE_MAX_ROWS" in reponse.answer  # le réglage reste en pied


def test_une_table_coupee_mais_pas_lue_ne_salit_pas_un_chiffre_juste(tmp_path, registry):  # noqa: F811
    """3 des 6 croisements enregistrés avec une coupe ne lisaient pas la table coupée."""
    reponse = croise(
        tmp_path, registry, "SELECT COUNT(*) AS n FROM referentiel_stations", "Une station."
    )

    assert reponse.answer.startswith("Une station.")
    assert PARTIEL not in reponse.answer
    assert "DAA_CROSSING_TABLE_MAX_ROWS" in reponse.answer


def test_les_plafonds_sont_ceux_que_la_mesure_justifie():
    """Mesures : docs/ARCHITECTURE.md, « Table coupée dans une analyse Python »."""
    reglages = Settings(_env_file=None)

    assert reglages.analysis_table_max_rows == 200_000
    assert reglages.analysis_duckdb_max_rows == 600_000
    assert reglages.crossing_table_max_rows == 200_000


def test_rien_n_est_dit_quand_rien_n_est_coupe(tmp_path, registry):  # noqa: F811
    reponse = croise(tmp_path, registry, MOYENNE, "La moyenne est de 40 heures.", plafond=100)

    assert reponse.answer.startswith("La moyenne est de 40 heures.")
    assert "Données tronquées" not in reponse.answer


def test_le_tableau_tire_d_une_table_coupee_est_garde_comme_partiel(tmp_path, registry):  # noqa: F811
    """Sinon le tour suivant recompte dessus sans rien savoir de la coupe."""
    croise(tmp_path, registry, MOYENNE, "15 heures.", conversation_id="fil")

    [tableau] = ConversationWorkspace(tmp_path / "fils", "fil").catalogue()
    assert tableau.tronque is True


@pytest.mark.parametrize("tronque", [True, False])
def test_une_requete_sur_un_tableau_du_fil_dit_s_il_est_partiel(
    tmp_path,
    registry,  # noqa: F811
    monkeypatch,
    tronque,
):
    """Le chemin SQL sur `resultat_1` ne disait rien : seul le chemin d'analyse prévenait."""
    espace = ConversationWorkspace(tmp_path, "fil")
    espace.save_table(["n"], [[1], [2]], "les ventes", tronque=tronque)
    llm = (
        ScriptedLLM()
        .script(PLANNER, [plan_response(Plan(capability="query", source="resultat_1"))])
        .script(
            RETRIEVAL,
            [
                tool_call("run_sql", {"query": "SELECT COUNT(*) AS n FROM resultat_1"}),
                text("Il y a 2 ventes."),
            ],
        )
    )

    reponse = orchestrateur(llm, registry, workspace_dir=tmp_path).ask(
        "combien de ventes dans resultat_1 ?", conversation_id="fil"
    )

    assert "Il y a 2 ventes." in reponse.answer
    assert reponse.answer.startswith(PARTIEL) is tronque
    assert ("DAA_RETRIEVAL_MAX_ROWS" in reponse.answer) is tronque


def analyse(registry, monkeypatch, code: str):  # noqa: F811
    base_sql(monkeypatch, {"ventes": [(i, "x") for i in range(1, 6)], "clients": [(7, "z")]})
    llm = (
        ScriptedLLM()
        .script(PLANNER, [plan_response(Plan(capability="analyze", source="base"))])
        .script(ANALYSIS, [text(f"```python\n{code}\n```")])
        .script(SYNTHESIS, [text("Voici l'analyse.")])
    )
    return orchestrateur(llm, registry, analysis_table_max_rows=2).ask("Trace la répartition")


@pytest.mark.parametrize(
    ("code", "partiel"),
    [
        ("print(len(pd.read_csv('/data/ventes.csv')))", True),
        ("print([len(pd.read_csv(f)) for f in glob.glob('/data/*.csv')])", True),
        ("print(len(pd.read_csv('/data/clients.csv')))", False),
    ],
)
def test_le_code_d_analyse_suit_la_meme_regle(registry, monkeypatch, code, partiel):  # noqa: F811
    reponse = analyse(registry, monkeypatch, code)

    assert reponse.answer.startswith(PARTIEL) is partiel
    assert "DAA_ANALYSIS_TABLE_MAX_ROWS" in reponse.answer


def test_un_rejeu_sur_une_table_coupee_s_annonce_partiel_aussi(registry, monkeypatch, tmp_path):  # noqa: F811
    base_sql(monkeypatch, {"ventes": [(i, "x") for i in range(1, 6)]})
    ConversationWorkspace(tmp_path, "fil").save_code(
        "print('rouge')", "trace les ventes", source="base", figures=1
    )
    code = "print(len(pd.read_csv('/data/ventes.csv')))"
    llm = (
        ScriptedLLM()
        .script(
            RAPPEL,
            [
                tool_call("rejouer_un_code", {"nom": "graphique_1", "modification": "en bleu"}),
                text("Le graphique est en bleu : 2 ventes."),
            ],
        )
        .script(ANALYSIS, [text(f"```python\n{code}\n```")])
        .script(SYNTHESIS, [text("Voici le graphique repris.")])
    )

    reponse = orchestrateur(llm, registry, analysis_table_max_rows=2, workspace_dir=tmp_path).ask(
        "remets-le en bleu", conversation_id="fil"
    )

    assert reponse.answer.startswith(PARTIEL)

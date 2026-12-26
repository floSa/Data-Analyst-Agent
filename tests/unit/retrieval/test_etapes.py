"""Une question qui enchaîne deux calculs : le premier résultat devient une table."""

from pathlib import Path

import duckdb
import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from data_analyst_agent.agents.retrieval.agent import run_retrieval
from data_analyst_agent.agents.retrieval.catalog import DuckDBSource, open_source
from data_analyst_agent.agents.retrieval.etapes import (
    Etape,
    avec_les_etapes,
    ce_qui_manque,
    decouper,
)
from data_analyst_agent.agents.retrieval.sql import QueryResult
from data_analyst_agent.config import Settings

ENTREPOT = "Quel entrepôt a le plus de sorties, et quel produit en sort le plus ?"
PART = "Quel entrepôt a le plus de sorties, et quelle part des sorties fait-il ?"
RANG = "Quel produit sort le plus, et à quel rang est-il en stock ?"

PAR_ENTREPOT = (
    "SELECT entrepot, sum(quantite) AS total FROM sorties GROUP BY entrepot "
    "ORDER BY total DESC LIMIT 1"
)
PARTOUT = (
    "SELECT produit, sum(quantite) AS total FROM sorties GROUP BY produit ORDER BY total DESC "
    "LIMIT 1"
)
DANS_L_ENTREPOT = PARTOUT.replace("FROM sorties", "FROM sorties JOIN etape_1 USING (entrepot)")


@pytest.fixture(scope="module")
def adapter(tmp_path_factory):
    chemin: Path = tmp_path_factory.mktemp("etapes") / "stocks.duckdb"
    with duckdb.connect(str(chemin)) as base:
        base.execute("CREATE TABLE sorties (entrepot TEXT, produit TEXT, quantite INTEGER)")
        # Lille sort le plus (90), surtout du A ; le B sort le plus tous entrepôts confondus.
        base.execute(
            "INSERT INTO sorties VALUES ('E-LIL','A',60), ('E-LIL','B',30), ('E-LYO','B',50)"
        )
        base.execute("CREATE TABLE produits (produit TEXT PRIMARY KEY)")
        base.execute("INSERT INTO produits VALUES ('A'), ('B')")
    source = open_source(DuckDBSource(name="stocks", path=chemin))
    yield source
    source.close()


def repondre(question: str, etapes: list[str], adapter):
    """Joue un modèle qui rend ``etapes`` dans l'ordre ; rend la sortie et ce qu'il a reçu."""
    reste = list(etapes)
    recus: list[str] = []

    def modele(messages, info):
        recus.append(str(messages[-1].parts))
        etape = reste.pop(0)
        requete = etape.startswith(("SELECT", "WITH"))
        part = ToolCallPart("run_sql", {"query": etape}) if requete else TextPart(etape)
        return ModelResponse(parts=[part])

    sortie = run_retrieval(
        question,
        adapter=adapter,
        model=FunctionModel(modele),
        settings=Settings(_env_file=None),
        demandes=decouper(question),
    )
    assert not reste
    return sortie, recus


# --- le découpage --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "demandes"),
    [
        (ENTREPOT, ("Quel entrepôt a le plus de sorties ?", "Quel produit en sort le plus ?")),
        (
            "Qui était notre meilleur client en 2024, et qu\u2019a-t-il acheté en 2025 ?",
            ("Qui était notre meilleur client en 2024 ?", "Qu'a-t-il acheté en 2025 ?"),
        ),
        (
            "Quelle machine s'arrête le plus, et ses arrêts durent-ils plus que la moyenne ?",
            ("Quelle machine s'arrête le plus ?", "Ses arrêts durent-ils plus que la moyenne ?"),
        ),
        (
            "Parmi nos cinq meilleurs clients, lequel a passé le moins de commandes ?",
            ("Quels sont nos cinq meilleurs clients ?", "Lequel a passé le moins de commandes ?"),
        ),
        (
            "Quel produit se vend le plus ? À quel rang est-il en chiffre d'affaires ?",
            ("Quel produit se vend le plus ?", "À quel rang est-il en chiffre d'affaires ?"),
        ),
    ],
)
def test_une_question_enchainee_est_decoupee_dans_ses_mots(question, demandes):
    assert decouper(question) == demandes


@pytest.mark.parametrize(
    "question",
    [
        "Quel est notre chiffre d'affaires par mois et par canal ?",
        "Combien avons-nous de clients, et combien de commandes ?",  # rien n'en dépend
        "Quels produits coûtent plus de 500 € et se vendent le moins ?",
        "Combien de commandes le derailleur, à Grenoble, nous a-t-il passées ?",
        "Combien de vélos l'atelier Peinture et Finition a-t-il produits ?",
        "Quel client a la plus petite moyenne de jours, et quelle est cette moyenne ?",
        "Trace la courbe des ventes, et quel mois est-il le meilleur ?",
        "Où et quand ?",
        "",
    ],
)
def test_une_question_simple_ne_l_est_pas(question):
    assert decouper(question) == ()


# --- le résultat transmis par une table ----------------------------------------------


def test_le_resultat_de_la_premiere_requete_est_une_table(adapter):
    sortie, recus = repondre(ENTREPOT, [PAR_ENTREPOT, DANS_L_ENTREPOT, "Lille, A."], adapter)
    assert "1. Quel entrepôt a le plus de sorties ?" in recus[0]
    assert "gardé dans la table `etape_1` (entrepot, total)" in recus[1]
    assert "Demande 2 : « Quel produit en sort le plus ? »" in recus[1]
    assert sortie.result.rows == [["A", 60]]
    # Le SQL montré à l'utilisateur s'exécute tel quel.
    assert adapter.run(sortie.sql).rows == [["A", 60]]


ETAPE = Etape("etape_1", "SELECT 1 AS x", QueryResult(columns=["x"], rows=[[1]], row_count=1))


@pytest.mark.parametrize(
    ("requete", "attendue"),
    [
        ("SELECT 2", "SELECT 2"),
        ("SELECT x FROM etape_1", "WITH etape_1 AS (\nSELECT 1 AS x\n)\nSELECT x FROM etape_1"),
        (
            "with t as (select x from etape_1) select * from t",
            "WITH etape_1 AS (\nSELECT 1 AS x\n),\nt as (select x from etape_1) select * from t",
        ),
        (
            "WITH RECURSIVE t AS (SELECT x FROM etape_1) SELECT * FROM t",
            "WITH RECURSIVE etape_1 AS (\nSELECT 1 AS x\n),\n"
            "t AS (SELECT x FROM etape_1) SELECT * FROM t",
        ),
        # Le modèle écrit la sienne : on ne la double pas.
        ("WITH etape_1 AS (SELECT 3) SELECT * FROM etape_1",) * 2,
        ("SELECT x FROM etape_10", "SELECT x FROM etape_10"),
    ],
)
def test_la_definition_de_l_etape_precede_la_requete(requete, attendue):
    assert avec_les_etapes(requete, [ETAPE]) == attendue


def test_une_etape_se_lit_a_travers_une_autre_et_malgre_un_commentaire(adapter):
    requetes = [
        PAR_ENTREPOT + " -- le premier",
        "SELECT entrepot, 'A' AS produit FROM etape_1;",
        "SELECT sum(quantite) FROM sorties JOIN etape_2 USING (entrepot, produit)",
    ]
    sortie, _ = repondre(ENTREPOT, [*requetes, "Lille, 60."], adapter)
    assert sortie.result.rows == [[60]]


# --- chaque demande a son calcul ------------------------------------------------------


def test_le_calcul_qui_perd_l_etape_est_refuse_une_fois(adapter):
    """Le défaut mesuré : le bon entrepôt, puis le produit le plus sorti de tous."""
    etapes = [PAR_ENTREPOT, PARTOUT, "Lille, et B.", DANS_L_ENTREPOT, "Lille, et A."]
    sortie, recus = repondre(ENTREPOT, etapes, adapter)
    assert "ne reprend ce que la demande 1 a établi (E-LIL)" in recus[3]
    assert sortie.summary == "Lille, et A."
    assert sortie.result.rows == [["A", 60]]


def test_un_calcul_faux_puis_une_etape_perdue_sont_renvoyes_chacun_une_fois(adapter):
    """Deux renvois dans le même tour : le second ne doit pas faire échouer la réponse."""
    multipliee = (
        "SELECT s.produit, sum(s.quantite) AS total FROM sorties s JOIN sorties p "
        "ON p.produit = s.produit GROUP BY s.produit ORDER BY total DESC LIMIT 1"
    )
    etapes = [PAR_ENTREPOT, multipliee, "B.", PARTOUT, "B.", DANS_L_ENTREPOT, "A."]
    sortie, _ = repondre(ENTREPOT, etapes, adapter)
    assert sortie.summary == "A."


def test_un_modele_qui_insiste_est_servi(adapter):
    sortie, _ = repondre(ENTREPOT, [PAR_ENTREPOT, PARTOUT, "B.", "Toujours B."], adapter)
    assert sortie.summary == "Toujours B."


def test_deux_classements_dans_une_requete_sont_refuses(adapter):
    """« GROUP BY client, produit LIMIT 1 » rend le plus gros couple, pas le meilleur client."""
    couples = (
        "SELECT s.entrepot, p.produit, sum(s.quantite) AS total FROM sorties s "
        "JOIN produits p ON p.produit = s.produit "
        "GROUP BY s.entrepot, p.produit ORDER BY total DESC LIMIT 1"
    )
    etapes = [couples, "Lille, A.", PAR_ENTREPOT, DANS_L_ENTREPOT, "Lille, A : 60."]
    _, recus = repondre(ENTREPOT, etapes, adapter)
    assert "regroupe selon deux critères" in recus[2]


@pytest.mark.parametrize(
    ("question", "requete"),
    [
        # Les deux mesures du même objet : une requête suffit, et elle est juste.
        (
            "Quel entrepôt a le plus de sorties, et combien de produits en sort-il ?",
            "SELECT entrepot, sum(quantite) AS total, count(DISTINCT produit) AS n FROM sorties "
            "GROUP BY entrepot ORDER BY total DESC LIMIT 1",
        ),
        # Une fenêtre par entrepôt fait les deux classements.
        (
            ENTREPOT,
            "SELECT * FROM (SELECT entrepot, produit, sum(quantite) AS q, sum(sum(quantite)) OVER "
            "(PARTITION BY entrepot) AS t FROM sorties GROUP BY entrepot, produit) x "
            "ORDER BY t DESC, q DESC LIMIT 1",
        ),
    ],
)
def test_une_seule_requete_juste_est_servie(question, requete, adapter):
    sortie, _ = repondre(question, [requete, "Lille."], adapter)
    assert sortie.summary == "Lille."


@pytest.mark.parametrize(
    ("question", "seconde", "attendu"),
    [
        (PART, "SELECT sum(total) FROM etape_1", "attend un rapport"),
        (
            PART,
            "SELECT 100.0 * (SELECT total FROM etape_1) / sum(quantite) FROM sorties",
            "",
        ),
        (RANG, "SELECT produit, stock FROM s JOIN etape_1 USING (produit)", "attend un rang"),
        (
            RANG,
            "SELECT * FROM (SELECT produit, rank() OVER (ORDER BY stock) AS r FROM s) t "
            "WHERE produit = 'A'",
            "",
        ),
        (ENTREPOT, PARTOUT.replace("GROUP", "WHERE entrepot = 'E-LIL' GROUP"), ""),
        # Une sous-requête peut refaire l'étape : dans le doute, rien.
        (ENTREPOT, "SELECT max(p) FROM (SELECT produit AS p FROM sorties)", ""),
        (ENTREPOT, "pas du ( SQL", ""),
    ],
)
def test_ce_qui_manque(question, seconde, attendu):
    premiere = QueryResult(columns=["code", "total"], rows=[["E-LIL", 90]], row_count=1)
    autre = QueryResult(columns=["code", "total"], rows=[["B", 80]], row_count=1)
    etapes = [Etape("etape_1", PAR_ENTREPOT, premiere), Etape("etape_2", seconde, autre)]
    manque = ce_qui_manque(decouper(question), etapes, "Voici.")
    assert attendu in manque if attendu else manque == ""


def test_dire_que_la_source_ne_porte_pas_la_suite_est_une_reponse(adapter):
    question = "Quel entrepôt a le plus de sorties, et quelle est sa température ?"
    reponse = "Lille ; la température n'existe pas dans cette source."
    sortie, _ = repondre(question, [PAR_ENTREPOT, reponse], adapter)
    assert sortie.summary == reponse


def test_une_premiere_demande_sans_resultat_ne_reclame_pas_la_suite(adapter):
    vide = PAR_ENTREPOT.replace("GROUP", "WHERE quantite > 999 GROUP", 1)
    sortie, _ = repondre(ENTREPOT, [vide, "Rien ne correspond."], adapter)
    assert sortie.summary == "Rien ne correspond."


def test_plusieurs_lignes_pour_une_demande_au_singulier_se_disent(adapter):
    toutes = PAR_ENTREPOT.replace(" LIMIT 1", "")
    _, recus = repondre(ENTREPOT, [toutes, DANS_L_ENTREPOT, "Voici."], adapter)
    assert "Elle a 2 lignes et la demande 1 en vise une" in recus[1]


def test_une_question_simple_recoit_le_meme_texte_qu_avant(adapter):
    _, recus = repondre("Combien de sorties ?", ["SELECT count(*) FROM sorties", "3."], adapter)
    assert "demandes" not in recus[0]
    assert "etape_1" not in recus[1]

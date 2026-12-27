"""Des lignes comptées à la place des objets de la question, sur une petite base réelle."""

from __future__ import annotations

import duckdb
import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from data_analyst_agent.agents.retrieval.agent import run_retrieval
from data_analyst_agent.agents.retrieval.duckdb_excel import DuckDBAdapter
from data_analyst_agent.agents.retrieval.etapes import decouper
from data_analyst_agent.agents.retrieval.objets import objet_compte, objet_repete
from data_analyst_agent.config import Settings

LIGNES = "FROM lignes_commande l JOIN produits p ON p.produit_id = l.produit_id"
JOINTES = f"{LIGNES} JOIN commandes c ON c.commande_id = l.commande_id"
PART = "Quelle part des commandes comporte un accessoire ?"
COMBIEN = "Combien de commandes contiennent un accessoire ?"


@pytest.fixture
def base():
    connexion = duckdb.connect(":memory:")
    connexion.execute("""
        CREATE TABLE commandes AS SELECT * FROM (VALUES (1, 1), (2, 1), (3, 2), (4, 2))
            AS t(commande_id, client_id);
        CREATE TABLE lignes_commande AS SELECT * FROM (VALUES
            (1, 1, 1), (2, 1, 2), (3, 1, 3), (4, 2, 1), (5, 3, 2), (6, 4, 1))
            AS t(ligne_id, commande_id, produit_id);
        CREATE TABLE produits AS SELECT * FROM (VALUES
            (1, 'VEL-01', 'vélo'), (2, 'ACC-01', 'accessoire'), (3, 'ACC-02', 'accessoire'))
            AS t(produit_id, code_produit, famille);
        CREATE TABLE interventions AS SELECT * FROM (VALUES
            (1, 'Gare', 'câble'), (2, 'Gare', 'écran'), (3, 'Port', 'écran'))
            AS t(intervention_id, station_libelle, nature);
    """)
    return DuckDBAdapter(connexion, ["commandes", "lignes_commande", "produits", "interventions"])


def juger(base, question, sql, **etapes):
    base.run(sql)  # une requête que la base refuse ne prouverait rien
    return objet_repete(question, sql, base, **etapes)


FAUSSES = {
    "deux côtés en lignes": (
        PART,
        f"SELECT COUNT(*) FILTER (WHERE p.famille = 'accessoire') * 100.0 / COUNT(*) {LIGNES}",
    ),
    "somme de un": (
        PART,
        "SELECT ROUND(100.0 * SUM(CASE WHEN p.famille = 'accessoire' THEN 1 ELSE 0 END) "
        f"/ COUNT(*), 1) {JOINTES}",
    ),
    "objets sur lignes": (
        PART,
        f"SELECT COUNT(DISTINCT c.commande_id) * 100.0 / COUNT(*) {JOINTES} "
        "WHERE p.famille = 'accessoire'",
    ),
    "lignes sur objets": (
        PART,
        "SELECT 100.0 * (SELECT COUNT(*) FROM lignes_commande WHERE produit_id > 1) "
        "/ (SELECT COUNT(*) FROM commandes)",
    ),
    "calcul posé dans un WITH": (
        PART,
        "WITH utiles AS (SELECT produit_id FROM produits WHERE famille = 'accessoire'), "
        "t AS (SELECT COUNT(*) FILTER (WHERE produit_id IN (SELECT produit_id FROM utiles)) AS n, "
        "COUNT(*) AS total FROM lignes_commande) SELECT 100.0 * n / total FROM t",
    ),
    "un nombre": (COMBIEN, f"SELECT COUNT(*) {LIGNES} WHERE p.famille = 'accessoire'"),
    "la clé comptée sans DISTINCT": (
        COMBIEN,
        f"SELECT COUNT(c.commande_id) {JOINTES} WHERE p.famille = 'accessoire'",
    ),
    "par groupe": (
        "Combien de commandes par famille de produit ?",
        f"SELECT p.famille, COUNT(*) AS commandes {LIGNES} GROUP BY p.famille",
    ),
    "le plus de": (
        "Quel client a le plus de commandes ?",
        f"SELECT c.client_id, COUNT(*) AS n {JOINTES} GROUP BY c.client_id ORDER BY n DESC LIMIT 1",
    ),
    "objet sans table à lui": (
        "Quel pourcentage des stations a eu un écran en panne ?",
        "SELECT 100.0 * COUNT(CASE WHEN nature = 'écran' THEN 1 END) / COUNT(*) FROM interventions",
    ),
    "parmi": (
        "Parmi les commandes, quel pourcentage contient un accessoire ?",
        f"SELECT COUNT(*) FILTER (WHERE p.famille = 'accessoire') * 100.0 / COUNT(*) {LIGNES}",
    ),
}
JUSTES = {
    "la bonne forme": (
        PART,
        "SELECT COUNT(DISTINCT CASE WHEN p.famille = 'accessoire' THEN c.commande_id END) * 100.0 "
        f"/ COUNT(DISTINCT c.commande_id) {JOINTES}",
    ),
    "les commandes elles-mêmes": (
        PART,
        "SELECT COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM lignes_commande l WHERE "
        "l.commande_id = c.commande_id AND l.produit_id > 1)) * 100.0 / COUNT(*) FROM commandes c",
    ),
    "des lignes déjà réduites aux objets": (
        COMBIEN,
        "SELECT COUNT(*) FROM (SELECT DISTINCT commande_id FROM lignes_commande) AS t",
    ),
    "une ligne par commande de toute façon": (
        COMBIEN,
        f"SELECT COUNT(*) {LIGNES} WHERE p.code_produit = 'ACC-01'",
    ),
    "un compte de lignes en plus du bon": (
        COMBIEN,
        f"SELECT COUNT(DISTINCT c.commande_id), COUNT(*) AS n {JOINTES} WHERE p.produit_id > 1",
    ),
    "ce que chaque commande contient": (
        "Combien de commandes ont au moins deux lignes ?",
        "SELECT commande_id, COUNT(*) FROM lignes_commande GROUP BY 1 HAVING COUNT(*) > 1",
    ),
    "des lignes demandées": (
        "Quel pourcentage des lignes de commande porte sur un accessoire ?",
        f"SELECT COUNT(*) FILTER (WHERE p.famille = 'accessoire') * 100.0 / COUNT(*) {LIGNES}",
    ),
    "une moyenne": (
        "Combien de produits une commande contient-elle en moyenne ?",
        "SELECT COUNT(*) * 1.0 / COUNT(DISTINCT commande_id) FROM lignes_commande",
    ),
    "deux choses comptées": (
        "Combien de commandes et combien de lignes ?",
        "SELECT COUNT(*) FROM lignes_commande",
    ),
    "un objet inconnu de la source": (
        "Combien de colis contiennent un accessoire ?",
        f"SELECT COUNT(*) {LIGNES} WHERE p.famille = 'accessoire'",
    ),
    "une autre grandeur": (
        "Parmi les commandes, quelle part des unités vient des accessoires ?",
        f"SELECT COUNT(*) FILTER (WHERE p.famille = 'accessoire') * 100.0 / COUNT(*) {LIGNES}",
    ),
}


@pytest.mark.parametrize(("question", "sql"), FAUSSES.values(), ids=FAUSSES)
def test_des_lignes_comptees_pour_des_objets(base, question, sql):
    trouve = juger(base, question, sql)
    assert trouve is not None
    assert trouve.lignes > trouve.distincts


@pytest.mark.parametrize(("question", "sql"), JUSTES.values(), ids=JUSTES)
def test_dans_le_doute_rien(base, question, sql):
    assert juger(base, question, sql) is None


def test_une_requete_illisible_se_tait(base):
    assert objet_repete(COMBIEN, "SELECT COUNT(* FROM", base) is None


@pytest.mark.parametrize(
    ("question", "objet"),
    [
        ("Quel pourcentage de nos 18 clients a commandé ?", "clients"),
        ("Quel motif revient le plus, et combien d\u2019arrêts a-t-il causés ?", "arrets"),
        ("Quelle part de l'ensemble des commandes est livrée ?", "commandes"),
        ("Parmi les clients, combien de commandes ont été annulées ?", "commandes"),
        ("Quel est notre chiffre d'affaires ?", ""),
    ],
)
def test_ce_que_la_question_compte(question, objet):
    assert objet_compte(question) == objet


def test_la_forme_proposee_ne_compte_que_des_objets(base):
    dite = juger(base, *FAUSSES["deux côtés en lignes"]).pour_le_modele()
    assert "COUNT(DISTINCT CASE WHEN <condition> THEN l.commande_id END)" in dite
    assert "COUNT(*)" not in dite
    assert "6 lignes pour 4 commandes" in dite


def _repondre(base, question, *sorties):
    """L'agent, avec un modèle qui rend ces requêtes et ces phrases dans l'ordre."""
    reste, recues = list(sorties), []

    def modele(messages, _info):
        recues.append(str(messages[-1]))
        sortie = reste.pop(0)
        appel = sortie.startswith(("SELECT", "WITH"))
        partie = ToolCallPart("run_sql", {"query": sortie}) if appel else TextPart(sortie)
        return ModelResponse(parts=[partie])

    rendu = run_retrieval(
        question,
        adapter=base,
        model=FunctionModel(modele),
        settings=Settings(_env_file=None),
        demandes=decouper(question),
    )
    assert not reste
    return rendu, recues


FAUTIVE, CORRIGEE = FAUSSES["deux côtés en lignes"][1], JUSTES["la bonne forme"][1]


def test_la_requete_repart_une_fois_et_un_seul_aller_retour_s_ajoute(base):
    rendu, recues = _repondre(base, PART, FAUTIVE, CORRIGEE, "50 %")
    assert "REMARQUE" in recues[1]
    assert "REMARQUE" not in recues[2]
    assert rendu.sql == CORRIGEE
    assert not rendu.avertissement


def test_une_requete_maintenue_est_servie_avec_l_avertissement(base):
    autre = FAUTIVE.replace("100.0", "100")
    rendu, recues = _repondre(base, PART, FAUTIVE, autre, "50 %")
    assert "REMARQUE" not in recues[2]
    assert "compte des lignes et non des commandes" in rendu.avertissement


def test_sans_nouvelle_requete_la_reponse_est_refusee_une_fois(base):
    rendu, recues = _repondre(base, PART, FAUTIVE, "50 %", "50 %")
    assert "Réponse refusée" in recues[2]
    assert rendu.avertissement


def test_la_premiere_demande_n_est_pas_jugee_sur_l_objet_de_la_seconde(base):
    question = "Quelle famille est la plus fréquente, et combien de commandes la contiennent-elle ?"
    demandes = decouper(question)
    assert len(demandes) == 2
    premiere = f"SELECT p.famille, COUNT(*) AS n {LIGNES} GROUP BY p.famille ORDER BY n DESC"
    assert juger(base, question, premiere, demandes=demandes) is None
    # La même, refaite : on ne sait plus à quelle demande elle répond.
    assert juger(base, question, premiere, demandes=demandes, etapes=[object()]) is None


def test_la_seconde_demande_est_jugee_et_l_etape_fausse_n_est_pas_gardee(base):
    question = "Quelle famille est la plus fréquente, et combien de commandes la contiennent-elle ?"
    premiere = (
        f"SELECT p.famille, COUNT(*) AS n {LIGNES} GROUP BY p.famille ORDER BY n DESC, 1 LIMIT 1"
    )
    seconde = f"SELECT COUNT(*) AS n {LIGNES} WHERE p.famille = (SELECT famille FROM etape_1)"
    corrigee = seconde.replace("COUNT(*)", "COUNT(DISTINCT l.commande_id)")
    rendu, recues = _repondre(base, question, premiere, seconde, corrigee, "Accessoire, 2.")
    assert "etape_1" in recues[1]
    assert "REMARQUE" not in recues[1]
    assert "REMARQUE" in recues[2]
    assert "etape_2" not in recues[2]
    assert "etape_2" in recues[3]
    assert [tuple(r) for r in rendu.result.rows] == [(2,)]
    assert not rendu.avertissement


def test_parmi_garde_son_objet_meme_decoupe(base):
    question = "Parmi les commandes livrées, quelle part contient un accessoire, en pourcentage ?"
    demandes = decouper(question)
    assert len(demandes) == 2
    assert juger(base, question, FAUTIVE, demandes=demandes, etapes=[object()]) is not None

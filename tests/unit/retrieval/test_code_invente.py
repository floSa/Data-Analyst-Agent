"""Un filtre sur un code que rien n'a donné : relevé, renvoyé une fois, puis averti.

Le défaut : « combien Cycles de la Rade nous a-t-il rapporté ? » filtrait sur un ``CLI-15``
inventé, et servait le chiffre d'un autre client sous le nom demandé.
"""

from __future__ import annotations

import duckdb
import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from data_analyst_agent.agents.retrieval.agent import run_retrieval
from data_analyst_agent.agents.retrieval.duckdb_excel import DuckDBAdapter
from data_analyst_agent.agents.retrieval.verification import code_invente, codes_lus
from data_analyst_agent.config import Settings

QUESTION = "Combien le client Cycles de la Rade nous a-t-il rapporté ?"
DEVINEE = (
    "SELECT sum(montant) AS total FROM commandes JOIN clients USING (client_id) "
    "WHERE code_client = 'CLI-15'"
)
CHERCHEE = "SELECT code_client, raison_sociale FROM clients WHERE raison_sociale ILIKE '%rade%'"
JUSTE = DEVINEE.replace("CLI-15", "CLI-01")


@pytest.fixture
def base():
    connection = duckdb.connect(":memory:")
    connection.execute("""
        CREATE TABLE clients (client_id INTEGER PRIMARY KEY, code_client TEXT,
            raison_sociale TEXT, canal TEXT);
        INSERT INTO clients VALUES (1, 'CLI-01', 'Cycles de la Rade', 'magasin'),
            (15, 'CLI-15', 'velo-direct.fr', 'en ligne'), (16, 'CLI-16', 'Roue Libre', 'magasin');
        CREATE TABLE commandes (commande_id INTEGER PRIMARY KEY, client_id INTEGER REFERENCES
            clients(client_id), statut TEXT, montant INTEGER);
        INSERT INTO commandes VALUES (1, 1, 'LIV', 900), (2, 15, 'LIV', 50), (3, 15, 'ANN', 7);
        CREATE TABLE bornes AS SELECT * FROM (VALUES (1, 'T2', 'E-LYO', 'M-004'),
            (2, 'CCS', 'E-LYO', 'M-005')) t(n, type_prise, code_entrepot, code_machine);
        ALTER TABLE bornes ADD COLUMN pose TIMESTAMP DEFAULT '2025-03-01';
    """)
    adapter = DuckDBAdapter(connection, ["clients", "commandes", "bornes"])
    yield adapter
    adapter.close()


def juger(base, sql, question=QUESTION, vus=()):
    return code_invente(sql, question, set(vus), base.schema(), base, base.run(sql))


def test_un_code_devine_est_releve_et_dit_ou_chercher_le_nom(base):
    trouve = juger(base, DEVINEE)
    assert (trouve.colonne, trouve.valeur) == ("code_client", "CLI-15")
    assert trouve.libelles == (("clients", "raison_sociale"),)
    assert "`clients.raison_sociale`" in trouve.pour_le_modele()
    assert "CLI-15" in trouve.pour_l_utilisateur()


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT count(*) FROM clients WHERE code_client IN ('CLI-15', 'CLI-16')",
        "SELECT count(*) FROM commandes WHERE client_id = 15",
        "SELECT count(*) FROM clients WHERE 'CLI-15' = upper(code_client)",
        "WITH c AS (SELECT client_id FROM clients WHERE code_client = 'CLI-15') SELECT * FROM c",
        "SELECT sum(CASE WHEN code_client = 'CLI-15' THEN 1 END) FROM clients",
    ],
)
def test_le_code_est_releve_ou_qu_il_soit(base, sql):
    assert juger(base, sql) is not None


@pytest.mark.parametrize(
    ("sql", "question"),
    [
        # le code est écrit dans la question, sous une forme ou une autre
        (DEVINEE, "Combien CLI-15 nous a-t-il rapporté ?"),
        (DEVINEE, "combien rapporte cli15 ?"),
        ("SELECT * FROM bornes WHERE code_machine = 'M-004'", "que fait la machine 4 ?"),
        ("SELECT * FROM commandes WHERE client_id = 15", "les commandes du client n° 15"),
        # une catégorie, dont le schéma liste les valeurs
        ("SELECT * FROM bornes WHERE type_prise = 'T2'", "combien de bornes lentes ?"),
        ("SELECT * FROM commandes WHERE statut <> 'ANN'", "le chiffre d'affaires ?"),
        ("SELECT * FROM commandes WHERE statut = 'LIV'", "combien de livrées ?"),
        # un code parlant, un nom, un motif, un code écarté, un nombre qui n'est pas une clé
        ("SELECT * FROM bornes WHERE code_entrepot = 'E-LYO'", "le stock de Lyon ?"),
        ("SELECT * FROM clients WHERE raison_sociale = 'Roue Libre'", "et la roue libre ?"),
        ("SELECT * FROM clients WHERE code_client LIKE 'CLI-%'", "combien de clients ?"),
        ("SELECT * FROM clients WHERE code_client <> 'CLI-15'", "les autres clients ?"),
        ("SELECT * FROM commandes WHERE montant = 900", "la plus grosse commande ?"),
        ("SELECT * FROM bornes WHERE pose = '2025-03-01T00:00:00'", "les bornes de mars ?"),
        ("SELECT 1 WHERE 1 = 1", "?"),
    ],
)
def test_ce_qui_n_est_pas_un_code_invente_ne_dit_rien(base, sql, question):
    assert juger(base, sql, question) is None


def test_un_code_lu_dans_un_resultat_precedent_est_connu(base):
    vus = codes_lus(CHERCHEE, base.run(CHERCHEE).rows)
    assert juger(base, JUSTE, vus=vus) is None
    assert juger(base, DEVINEE, vus=vus) is not None


def test_le_code_que_la_requete_a_pose_elle_meme_n_est_pas_un_code_lu(base):
    sql = "SELECT code_client, canal FROM clients WHERE code_client = 'CLI-15'"
    assert "cli-15" not in codes_lus(sql, base.run(sql).rows)


def test_un_code_devine_juste_se_voit_au_nom_qu_il_rend(base):
    sql = "SELECT raison_sociale, client_id FROM clients WHERE code_client = '{}'"
    assert juger(base, sql.format("CLI-01")) is None
    assert juger(base, sql.format("CLI-15")) is not None


def test_l_annee_de_la_question_ne_donne_pas_un_code(base):
    assert juger(base, DEVINEE, "Combien la Rade a-t-elle rapporté en 2015 ?") is not None
    assert juger(base, DEVINEE, "Combien la Rade a-t-elle rapporté le 2025-12-15 ?") is not None


def test_une_source_sans_nom_le_dit_au_lieu_d_envoyer_chercher(base):
    trouve = juger(base, "SELECT * FROM bornes WHERE code_machine = 'M-004'", "le four ?")
    assert trouve.libelles == ()
    assert "ne relie ce code à aucun nom" in trouve.pour_le_modele()


def test_un_sql_illisible_ne_dit_rien(base):
    assert code_invente("SELECT ((", QUESTION, set(), base.schema(), base) is None
    assert codes_lus("SELECT ((", [["CLI-15"]]) == set()


def jouer(base, *etapes):
    restantes = [ModelResponse(parts=[e]) for e in etapes]
    recus: list[str] = []

    def repondre(messages, info):
        recus[:] = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        return restantes.pop(0)

    issue = run_retrieval(
        QUESTION, adapter=base, model=FunctionModel(repondre), settings=Settings(_env_file=None)
    )
    return issue, recus


def test_la_relance_fait_chercher_le_nom_et_l_avertissement_tombe(base):
    issue, recus = jouer(
        base,
        ToolCallPart("run_sql", {"query": DEVINEE}),
        ToolCallPart("run_sql", {"query": CHERCHEE}),
        ToolCallPart("run_sql", {"query": JUSTE}),
        TextPart("900 €."),
    )
    assert [("tu l'as deviné" in r) for r in recus] == [True, False, False]
    assert (issue.result.rows, issue.avertissement) == ([[900]], "")


def test_un_modele_qui_insiste_est_servi_avec_l_avertissement(base):
    issue, _ = jouer(
        base,
        ToolCallPart("run_sql", {"query": DEVINEE}),
        TextPart("57 €."),
        TextPart("57 €, je confirme."),
    )
    assert issue.summary == "57 €, je confirme."
    assert "CLI-15" in issue.avertissement

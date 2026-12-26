"""La période demandée confrontée aux bornes lues dans la source."""

from datetime import date

import duckdb
import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from data_analyst_agent.agents.retrieval.agent import run_retrieval
from data_analyst_agent.agents.retrieval.duckdb_excel import DuckDBAdapter
from data_analyst_agent.agents.retrieval.periodes import periode_non_couverte, periodes_demandees
from data_analyst_agent.config import Settings

PAR_DATE = ["SELECT count(*) FROM commandes WHERE date_commande >= '2024-01-01'"]
CREES = "SELECT count(*) FROM clients c WHERE c.date_creation < '2024-01-01'"
INSTALLEES = "SELECT count(*) FROM machines WHERE annee_installation = 2018"
AUJOURD_HUI = date(2026, 12, 26)


@pytest.fixture
def base(tmp_path):
    """Des commandes de 2025, des clients créés de 2022 à 2024, une machine de 2018."""
    chemin = tmp_path / "ventes.duckdb"
    with duckdb.connect(str(chemin)) as cnx:
        cnx.execute("CREATE TABLE commandes (id INTEGER, date_commande DATE)")
        cnx.execute("INSERT INTO commandes VALUES (1, '2025-01-02'), (2, '2025-12-28')")
        cnx.execute("CREATE TABLE clients (id INTEGER, date_creation DATE)")
        cnx.execute("INSERT INTO clients VALUES (1, '2022-01-05'), (2, '2024-06-09')")
        cnx.execute("CREATE TABLE machines (id INTEGER, annee_installation INTEGER)")
        cnx.execute("INSERT INTO machines VALUES (1, 2018)")
    return DuckDBAdapter.from_database(chemin)


@pytest.mark.parametrize(
    ("question", "attendu"),
    [
        ("Notre chiffre d'affaires en 2024 ?", [("2024", "2024-01-01", "2024-12-31")]),
        ("Le panier de l'été 2024 ?", [("été 2024", "2024-06-01", "2024-09-30")]),
        ("Les ventes de février 2026 ?", [("février 2026", "2026-02-01", "2026-02-28")]),
        ("Au 2e trimestre 2024 ?", [("2e trimestre 2024", "2024-04-01", "2024-06-30")]),
        ("Le second semestre de 2024", [("second semestre de 2024", "2024-07-01", "2024-12-31")]),
        ("Le CA du T4 2024 ?", [("T4 2024", "2024-10-01", "2024-12-31")]),
        (
            "Entre 2023 et 2024, combien ?",
            [("2023", "2023-01-01", "2023-12-31"), ("2024", "2024-01-01", "2024-12-31")],
        ),
        ("Les clients qui ont plus de 2000 unités ?", []),
        ("Quel est notre chiffre d'affaires 2024 ?", [("2024", "2024-01-01", "2024-12-31")]),
        ("Qui commande plus de 2000 par mois ?", []),
        ("Les commandes entre 2000 et 3000 ?", []),
        ("Un montant supérieur à 2000 ?", []),
        ("Les commandes après 2024 ?", []),
        ("Une facture de 2024 € ?", []),
        ("Combien de commandes en mars ?", []),
        ("L'ancienneté moyenne au 31 décembre 2025 ?", []),
        ("Les clients au 1er mars 2024 ?", []),
        ("Le produit VEL-2024 ?", []),
    ],
)
def test_les_periodes_ecrites_avec_leur_annee(question, attendu):
    lues = [(p.texte, str(p.debut), str(p.fin)) for p in periodes_demandees(question)]
    assert lues == attendu


def test_une_annee_absente_est_dite_avec_les_bornes(base):
    assert periode_non_couverte("Combien en 2024 ?", base, PAR_DATE, AUJOURD_HUI) == (
        "À noter : « 2024 » n'est pas dans cette source, qui va du 2 janvier 2025 "
        "au 28 décembre 2025 (`date_commande`)."
    )


def test_une_periode_en_partie_couverte_est_dite(base):
    creations = ["SELECT count(*) FROM clients WHERE date_creation >= '2024-01-01'"]
    dit = periode_non_couverte("Combien de clients créés en 2024 ?", base, creations, AUJOURD_HUI)
    assert "« 2024 » n'est qu'en partie dans cette source" in dit


@pytest.mark.parametrize(
    ("question", "sql"),
    [
        ("Combien de commandes en 2025 ?", PAR_DATE[0]),
        ("Combien de commandes en décembre 2025 ?", PAR_DATE[0]),
        ("Combien de clients créés en 2023 ?", CREES),
        ("Combien de machines installées en 2018 ?", INSTALLEES),
        ("Combien de clients créés en 2023 ?", "SELECT count(*) FROM clients"),
    ],
)
def test_une_periode_couverte_ne_dit_rien(base, question, sql):
    assert periode_non_couverte(question, base, [sql], AUJOURD_HUI) == ""


def test_l_annee_en_cours_s_arrete_a_aujourd_hui(base):
    """Le 10 janvier 2026, une source arrêtée au 28 décembre n'a rien perdu de visible."""
    question = "Combien de commandes en 2025 et en 2026 ?"
    assert "« 2026 »" in periode_non_couverte(question, base, PAR_DATE, AUJOURD_HUI)
    assert "« 2025 »" not in periode_non_couverte(question, base, PAR_DATE, AUJOURD_HUI)


def test_sans_date_dans_la_requete_on_regarde_toute_la_source(base):
    sans_date = ["SELECT count(*) FROM commandes"]
    assert "« 2026 »" in periode_non_couverte("Combien en 2026 ?", base, sans_date, AUJOURD_HUI)
    assert periode_non_couverte("Combien en 2023 ?", base, sans_date, AUJOURD_HUI) == ""


def test_un_alias_nomme_annee_n_est_pas_une_colonne_d_annee(base):
    par_an = "SELECT year(date_commande) AS annee, count(*) FROM commandes GROUP BY annee"
    assert "« 2024 »" in periode_non_couverte("Combien en 2024 ?", base, [par_an], AUJOURD_HUI)


@pytest.mark.parametrize(("annee", "dite"), [(2024, True), (2025, False)])
def test_la_reponse_porte_la_note(base, annee, dite):
    sql = f"SELECT count(*) FROM commandes WHERE year(date_commande) = {annee}"
    reste = [[ToolCallPart("run_sql", {"query": sql})], [TextPart("Voici le compte.")]]
    issue = run_retrieval(
        f"Combien de commandes en {annee} ?",
        adapter=base,
        model=FunctionModel(lambda messages, info: ModelResponse(parts=reste.pop(0))),
        settings=Settings(_env_file=None),
    )
    assert ("n'est pas dans cette source" in issue.avertissement) is dite

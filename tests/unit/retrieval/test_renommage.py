"""« Salaire moyen » ne doit pas être servi avec le prix du billet, sans un mot."""

from pathlib import Path

import pytest

from data_analyst_agent.agents.retrieval.catalog import Catalog, FileSource
from data_analyst_agent.agents.retrieval.renommage import grandeur_renommee
from data_analyst_agent.agents.retrieval.sql import ColumnInfo, SchemaInfo, TableInfo
from data_analyst_agent.config import Settings
from data_analyst_agent.orchestrator.graph import Orchestrator
from data_analyst_agent.orchestrator.plan import Plan
from helpers.scripted_llm import PLANNER, RETRIEVAL, ScriptedLLM, plan_response, text, tool_call

SCHEMA = SchemaInfo(
    tables=[
        TableInfo(
            name="titanic",
            columns=[
                ColumnInfo(name="Fare", type="DOUBLE"),
                ColumnInfo(name="Ville", type="TEXT"),
            ],
        )
    ]
)


def test_salaire_moyen_est_signale_a_l_utilisateur(tmp_path: Path):
    csv = tmp_path / "titanic.csv"
    csv.write_text("Name,Fare\na,30\nb,34.4\n", encoding="utf-8")
    llm = (
        ScriptedLLM()
        .script(PLANNER, [plan_response(Plan(capability="query", source="titanic"))])
        .script(
            RETRIEVAL,
            [
                tool_call("run_sql", {"query": "SELECT AVG(Fare) AS salaire_moyen FROM titanic"}),
                text("Le salaire moyen est de 32,20."),
            ],
        )
    )

    reponse = Orchestrator(
        settings=Settings(_env_file=None),
        model=llm.model(),
        catalog=Catalog(sources=[FileSource(name="titanic", path=csv)]),
    ).ask("Quel est le salaire moyen des passagers ?")

    assert "« salaire » n'est pas un nom de cette source" in reponse.answer
    assert "`AVG(Fare)`" in reponse.answer
    # Et le modèle l'a su avant de conclure.
    assert "« salaire » n'apparaît nulle part" in llm.prompts_for(RETRIEVAL)[-1]


@pytest.mark.parametrize(
    ("question", "sql"),
    [
        ("Combien de commandes par région ?", "SELECT Ville AS region, COUNT(*) FROM titanic"),
        ("Notre marge ?", "WITH t AS (SELECT SUM(Fare) AS marge_totale FROM titanic) SELECT 1"),
    ],
)
def test_un_alias_etranger_a_la_source_est_vu(question: str, sql: str):
    assert grandeur_renommee(sql, question, SCHEMA) is not None


@pytest.mark.parametrize(
    ("question", "sql", "dictionnaire"),
    [
        # le dictionnaire connaît le mot
        ("Le prix moyen ?", "SELECT AVG(Fare) AS prix_moyen FROM titanic", "Prix du billet"),
        # la colonne aussi, à l'accord près
        ("Quelles villes ?", "SELECT Ville AS villes FROM titanic", ""),
        # un alias que la question n'emploie pas n'usurpe aucun nom demandé
        ("Les plus chers ?", "SELECT MAX(Fare) AS tarif FROM titanic", ""),
        # un compte de lignes ne rebaptise aucune colonne
        ("Combien de voyageurs ?", "SELECT COUNT(*) AS voyageurs FROM titanic", ""),
        ("Le meilleur mois ?", "SELECT MAX(Ville) AS mois FROM titanic", ""),
        ("Qui dépasse 10 ?", "SELECT Fare > 10 AS depasse FROM titanic", ""),
        ("La moyenne ?", "SELECT AVG(Fare) AS moyenne FROM titanic", ""),
        ("Le salaire ?", "SELECT AVG( AS salaire FROM", ""),
    ],
)
def test_le_reste_ne_declenche_rien(question: str, sql: str, dictionnaire: str):
    assert grandeur_renommee(sql, question, SCHEMA, dictionnaire) is None

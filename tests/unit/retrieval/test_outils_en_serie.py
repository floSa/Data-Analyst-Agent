"""Deux outils demandés dans le même message ne partagent pas la connexion en même temps.

Vu en vrai (« quel entrepôt a le plus de sorties ? ») : ``get_schema`` et ``run_sql``
lancés ensemble lisaient chacun le résultat de l'autre. Ce jour-là, le schéma a échoué ;
un tableau pris pour un autre se serait servi sans un mot.
"""

import threading
import time

from pydantic_ai.models.function import FunctionModel

from data_analyst_agent.agents.retrieval.agent import run_retrieval
from data_analyst_agent.agents.retrieval.sql import QueryResult, SchemaInfo
from data_analyst_agent.config import Settings
from helpers.scripted_llm import text, tool_call


class Connexion:
    """Une source qui note si deux appels s'y chevauchent."""

    dialect = "duckdb"

    def __init__(self) -> None:
        self.verrou = threading.Lock()
        self.chevauchements = 0

    def _occupe(self) -> None:
        if not self.verrou.acquire(blocking=False):
            self.chevauchements += 1
            return
        time.sleep(0.05)
        self.verrou.release()

    def schema(self) -> SchemaInfo:
        self._occupe()
        return SchemaInfo(dialect="duckdb")

    def run(self, query: str, max_rows: int = 200) -> QueryResult:
        self._occupe()
        return QueryResult(columns=["n"], rows=[[1]])


def test_les_outils_d_un_meme_message_passent_l_un_apres_l_autre():
    base = Connexion()
    ensemble = tool_call("get_schema", {})
    ensemble.parts.extend(tool_call("run_sql", {"query": "SELECT 1 AS n"}).parts)
    reponses = iter([ensemble, text("Un.")])

    run_retrieval(
        "combien ?",
        adapter=base,
        model=FunctionModel(lambda _messages, _info: next(reponses)),
        settings=Settings(_env_file=None),
    )

    assert base.chevauchements == 0

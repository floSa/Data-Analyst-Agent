"""Le code Python d'une analyse reçoit les tables entières, et l'annonce quand il ne le peut pas.

Jusqu'au 28 décembre 2026, chaque table était coupée à 10 000 lignes : la télémétrie de
démonstration en a 547 200. Aucun modèle ici ; le code écrit d'avance tourne pour de vrai, dans ce
processus, sur les fichiers que l'orchestrateur prépare. Le vrai bac à sable est dans
`tests/integration/test_analyse_grande_table.py`.
"""

import contextlib
import io
from pathlib import Path

import duckdb
import joblib
import pandas as pd
import pytest
from sklearn.dummy import DummyRegressor
from test_analyse_source_sql import base_sql, registry  # noqa: F401

from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.catalog import (
    Catalog,
    DuckDBSource,
    FileSource,
    PostgresSource,
)
from data_analyst_agent.agents.retrieval.duckdb_excel import ecrire_en_csv
from data_analyst_agent.config import Settings
from data_analyst_agent.orchestrator.graph import Orchestrator
from data_analyst_agent.orchestrator.plan import Plan
from data_analyst_agent.orchestrator.workspace import ConversationWorkspace
from data_analyst_agent.sandbox.client import SandboxResult
from helpers.scripted_llm import (
    ANALYSIS,
    PLANNER,
    RETRIEVAL,
    SYNTHESIS,
    ScriptedLLM,
    plan_response,
    text,
    tool_call,
)

PARTIEL = "Avertissement sur ce résultat : il est partiel."
LIGNES = 12_000  # au-dessus de l'ancien plafond
TOTAL = sum(range(1, LIGNES + 1))
SOMME = "print(pd.read_csv('/data/ventes.csv')['n'].sum())"


class SandboxSurPlace:
    """Exécute le code dans ce processus, sur les fichiers réellement montés."""

    def __init__(self, dossier_monte: list[Path]) -> None:
        self.dossier = dossier_monte

    def execute(self, code: str, timeout: float | None = None) -> SandboxResult:
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            exec(code.replace("/data/", f"{self.dossier[0]}/"), {"pd": pd})
        return SandboxResult(status="ok", stdout=sortie.getvalue())


def analyser(source, registry, monkeypatch, code: str = SOMME, **reglages):  # noqa: F811
    """La réponse, et ce que le code a imprimé."""
    from data_analyst_agent.orchestrator import graph

    dossier: list[Path] = []
    resultats = []
    vrai = graph.run_analysis

    def espion(*args, data_files, **kwargs):
        dossier[:] = [Path(next(iter(data_files))).parent]
        resultats.append(vrai(*args, data_files=data_files, **kwargs))
        return resultats[-1]

    monkeypatch.setattr(graph, "run_analysis", espion)
    llm = (
        ScriptedLLM()
        .script(PLANNER, [plan_response(Plan(capability="analyze", source=source.name))])
        .script(ANALYSIS, [text(f"```python\n{code}\n```")])
        .script(SYNTHESIS, [text("Voici le total.")])
    )
    reponse = Orchestrator(
        model=llm.model(),
        catalog=Catalog(sources=[source]),
        registry=registry,
        settings=Settings(_env_file=None, **reglages),
        sandbox=SandboxSurPlace(dossier),
    ).ask("Trace le total des ventes")
    assert reponse.error is None
    return reponse, resultats[0].execution.stdout.strip()


@pytest.fixture
def base_duckdb(tmp_path: Path) -> DuckDBSource:
    chemin = tmp_path / "l'entrepôt.duckdb"  # l'apostrophe passe dans le SQL d'attache
    with duckdb.connect(str(chemin)) as connection:
        connection.execute(
            f"CREATE TABLE ventes AS SELECT i AS n, 'x' AS v FROM range(1, {LIGNES + 1}) t(i)"
        )
    return DuckDBSource(name="entrepot", path=chemin)


@pytest.fixture
def base_recopiee(monkeypatch) -> PostgresSource:
    base_sql(monkeypatch, {"ventes": [(i, "x") for i in range(1, LIGNES + 1)]})
    return PostgresSource(name="base", dsn="postgresql+pg8000://u:p@h/b")


@pytest.mark.parametrize("source", ["base_duckdb", "base_recopiee"])
def test_le_total_porte_sur_toute_la_table(source, registry, monkeypatch, request):  # noqa: F811
    reponse, imprime = analyser(request.getfixturevalue(source), registry, monkeypatch)

    assert imprime == str(TOTAL)
    assert PARTIEL not in reponse.answer
    assert "Données tronquées" not in reponse.answer


@pytest.mark.parametrize(
    ("source", "reglage"),
    [
        ("base_duckdb", "analysis_duckdb_max_rows"),
        ("base_recopiee", "analysis_table_max_rows"),
    ],
)
def test_au_dela_du_plafond_l_avertissement_ouvre_la_reponse(
    source,
    reglage,
    registry,  # noqa: F811
    monkeypatch,
    request,
):
    reponse, imprime = analyser(
        request.getfixturevalue(source), registry, monkeypatch, **{reglage: LIGNES - 1}
    )

    assert int(imprime) < TOTAL
    assert reponse.answer.startswith(PARTIEL)
    assert f"{LIGNES - 1} lignes (réglage DAA_{reglage.upper()})" in reponse.answer


def test_une_table_juste_au_plafond_n_est_pas_dite_coupee(base_duckdb, tmp_path):
    csv = tmp_path / "ventes.csv"

    assert ecrire_en_csv(base_duckdb.path, "ventes", csv, max_rows=LIGNES) is False
    assert len(pd.read_csv(csv)) == LIGNES
    assert ecrire_en_csv(base_duckdb.path, "ventes", csv, max_rows=LIGNES - 1) is True
    assert len(pd.read_csv(csv)) == LIGNES - 1


def test_la_limite_part_dans_la_requete(registry, monkeypatch):  # noqa: F811
    """Sinon le pilote Postgres rapatrie toute la table, quelle que soit sa taille."""
    from data_analyst_agent.agents.retrieval.duckdb_excel import DuckDBAdapter

    base_sql(monkeypatch, {"ventes": [(1, "x"), (2, "x"), (3, "x")]})
    requetes: list[str] = []
    vrai = DuckDBAdapter.run

    def espion(self, query, max_rows=200):
        requetes.append(query)
        return vrai(self, query, max_rows=max_rows)

    monkeypatch.setattr(DuckDBAdapter, "run", espion)
    analyser(
        PostgresSource(name="base", dsn="postgresql+pg8000://u:p@h/b"),
        registry,
        monkeypatch,
        analysis_table_max_rows=2,
    )

    assert "SELECT * FROM ventes LIMIT 3" in requetes


# --- prédiction en lot sur des données partielles ----------------------------------

ILOT = {
    "med_inc": 3.5,
    "house_age": 25,
    "ave_rooms": 5.2,
    "ave_bedrms": 1.1,
    "population": 1200,
    "ave_occup": 2.8,
    "latitude": 34.1,
    "longitude": -118.3,
}


def predire(tmp_path: Path, *, source: str, plafond: int, tronque: bool):
    """Un lot de trois îlots, depuis le catalogue (`ilots`) ou un tableau du fil (`resultat_1`)."""
    joblib.dump(DummyRegressor().fit(pd.DataFrame([ILOT]), [2.0]), tmp_path / "m.joblib")
    (tmp_path / "registry.yaml").write_text(
        "models:\n  - dataset: california_housing\n    task: regression\n"
        "    target: med_house_value\n    model_path: m.joblib\n    description: test\n",
        encoding="utf-8",
    )
    csv = tmp_path / "ilots.csv"
    pd.DataFrame([ILOT] * 3).to_csv(csv, index=False)
    ConversationWorkspace(tmp_path / "fils", "fil").save_table(
        list(ILOT), [list(ILOT.values())] * 3, "les îlots", tronque=tronque
    )
    plan = Plan(
        capability="fetch_then_predict",
        source=source,
        dataset="california_housing",
        data_question="Tous les îlots",
    )
    llm = (
        ScriptedLLM()
        .script(PLANNER, [plan_response(plan)])
        .script(
            RETRIEVAL,
            [tool_call("run_sql", {"query": f"SELECT * FROM {source}"}), text("3 lignes.")],
        )
    )
    return Orchestrator(
        model=llm.model(),
        catalog=Catalog(
            sources=[
                FileSource(
                    name="ilots",
                    path=csv,
                    features={"california_housing": {nom: nom for nom in ILOT}},
                )
            ]
        ),
        registry=Registry.load(tmp_path / "registry.yaml"),
        settings=Settings(
            _env_file=None, retrieval_max_rows=plafond, workspace_dir=tmp_path / "fils"
        ),
    ).ask(f"Prédis le prix de tous les îlots de {source}", conversation_id="fil")


@pytest.mark.parametrize(
    ("source", "plafond", "tronque", "partiel"),
    [
        ("resultat_1", 200, True, True),  # le tableau du fil est déjà un extrait
        ("ilots", 2, False, True),  # le lot est coupé en route
        ("resultat_1", 200, False, False),
        ("ilots", 200, True, False),  # un extrait traîne dans le fil, mais n'est pas lu
    ],
)
def test_un_lot_sur_des_donnees_partielles_previent_en_tete(
    tmp_path, source, plafond, tronque, partiel
):
    reponse = predire(tmp_path, source=source, plafond=plafond, tronque=tronque)

    assert reponse.error is None
    assert "moyenne" in reponse.answer
    assert reponse.answer.startswith(PARTIEL) is partiel
    if partiel:
        assert f"`{source}`" in reponse.answer.split("\n\n")[0]

"""Deux colonnes du même nom : le résultat reste lisible, et s'enregistre."""

import pytest

from data_analyst_agent.agents.retrieval.sql import build_result
from data_analyst_agent.orchestrator.workspace import ConversationWorkspace


@pytest.mark.parametrize(
    ("recus", "rendus"),
    [
        (["id", "nom"], ["id", "nom"]),
        (["nom", "nom", "nom"], ["nom", "nom_2", "nom_3"]),
        (["nom", "Nom"], ["nom", "Nom_2"]),
        (["nom", "nom", "nom_2"], ["nom", "nom_3", "nom_2"]),
    ],
)
def test_chaque_colonne_garde_un_nom_a_elle(recus, rendus) -> None:
    assert build_result(recus, [list(range(len(recus)))], 10).columns == rendus


def test_une_jointure_aux_noms_repetes_s_enregistre(tmp_path) -> None:
    resultat = build_result(["nom", "nom"], [["Rouen", "Hangar A"]], 10)
    artefact = ConversationWorkspace(tmp_path, "fil").save_table(
        resultat.columns, resultat.rows, "quel dépôt dans quelle ville ?"
    )
    assert artefact.columns == ["nom", "nom_2"]

"""Les vrais croisements de démonstration rendent le chiffre juste, sans modèle.

Demande la base Postgres de démonstration, que rien ne démarre ici :

    DEMO_PG_DSN=postgresql+pg8000://postgres:postgres@127.0.0.1:55461/daa_demonstration

Le SQL est écrit d'avance ; les valeurs attendues sont celles de `questions_table_coupee.py`,
de `questions_tables_entieres.py` et de `heures-rouen`, le cas d'origine (88,36 h au lieu de 17,92).
"""

import os
from pathlib import Path

import pytest

from data_analyst_agent.agents.retrieval.catalog import load_catalog
from data_analyst_agent.agents.retrieval.croisement import ouvrir_le_croisement
from data_analyst_agent.config import Settings

DSN = os.environ.get("DEMO_PG_DSN")
DEMO = Path(__file__).resolve().parents[2] / "sources" / "demonstration"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not DSN or not (DEMO / "telemetrie.duckdb").exists(),
        reason="DEMO_PG_DSN ou les fichiers de démonstration manquent",
    ),
]

SESSIONS = (
    "FROM exploitation_sessions s JOIN exploitation_bornes b ON b.borne_id = s.borne_id "
    "JOIN exploitation_stations st ON st.station_id = b.station_id "
)
STATIONS = SESSIONS + "JOIN referentiel_referentiel r ON r.code_station = st.code_station "
RELEVES = (
    "FROM telemetrie_releves_puissance p "
    "JOIN telemetrie_bornes_suivies t ON t.borne_id = p.borne_id "
)
CAS = {
    "heures-rouen": (
        "exploitation, referentiel",
        "SELECT AVG(ecart) / 3600 FROM (SELECT date_diff('second', "
        "LAG(d) OVER (ORDER BY d), d) AS ecart FROM (SELECT s.debut_session::TIMESTAMP AS d "
        + STATIONS
        + "WHERE r.libelle_station = 'Rouen — Université'))",
        17.92,
    ),
    "sessions-bretagne": (
        "exploitation, referentiel",
        "SELECT COUNT(*) " + STATIONS + "WHERE r.region = 'Bretagne'",
        8866,
    ),
    "energie-surchauffe": (
        "exploitation, telemetrie",
        "SELECT SUM(s.energie_kwh) " + SESSIONS + "WHERE b.code_borne IN (SELECT t.code_borne "
        "FROM telemetrie_incidents_reseau i JOIN telemetrie_bornes_suivies t "
        "ON t.borne_id = i.borne_id WHERE i.cause = 'surchauffe')",
        251_754.8,
    ),
    "puissance-rouen": (
        "telemetrie, referentiel",
        "SELECT AVG(p.puissance_kw) "
        + RELEVES
        + "JOIN referentiel_referentiel r ON r.code_station = t.code_station "
        "WHERE r.libelle_station = 'Rouen — Université' AND p.puissance_kw >= 0",
        69.46,
    ),
    "releves-ccs": (
        "telemetrie, exploitation",
        "SELECT COUNT(*) " + RELEVES + "JOIN exploitation_bornes b ON b.code_borne = t.code_borne "
        "WHERE b.type_prise = 'CCS'",
        178_560,
    ),
    "sessions-ecran": (
        "exploitation, interventions",
        "SELECT COUNT(*) " + SESSIONS + "WHERE st.nom IN (SELECT station_libelle "
        "FROM interventions_interventions WHERE nature = 'écran illisible')",
        29_818,
    ),
    "sessions-2024": (
        "exploitation, referentiel",
        "SELECT COUNT(*) " + STATIONS + "WHERE YEAR(r.date_mise_en_service::DATE) = 2024",
        3115,
    ),
}


@pytest.mark.parametrize("cle", CAS)
def test_le_chiffre_est_celui_des_tables_entieres(cle, monkeypatch):
    perimetre, sql, attendu = CAS[cle]
    for nom in ("USER", "PASSWORD", "HOST", "PORT"):
        monkeypatch.setenv(f"DAA_PG_{nom}", "inutile")
    catalogue = load_catalog(DEMO / "catalogue.yaml")
    catalogue.get("exploitation").dsn = DSN
    croisement = ouvrir_le_croisement(
        [catalogue.get(n) for n in perimetre.split(", ")],
        max_rows=Settings(_env_file=None).crossing_table_max_rows,
    )
    try:
        [[valeur]] = croisement.adapter.run(sql).rows
    finally:
        croisement.close()

    assert round(float(valeur), 2) == pytest.approx(attendu, abs=0.05 if attendu > 1000 else 0.005)
    assert croisement.tronquees == []

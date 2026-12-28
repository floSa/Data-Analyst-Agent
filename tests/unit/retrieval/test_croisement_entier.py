"""Un croisement calcule sur les tables ENTIÈRES, sans perdre une seule protection.

Une base DuckDB est lue sur place, attachée en lecture seule ; le reste est recopié jusqu'à
un plafond haut. Cf. docs/ARCHITECTURE.md, « Table coupée dans un croisement ».
"""

from pathlib import Path

import duckdb
import pytest

from data_analyst_agent.agents.retrieval import croisement as module
from data_analyst_agent.agents.retrieval.catalog import DuckDBSource, FileSource
from data_analyst_agent.agents.retrieval.croisement import ouvrir_le_croisement
from data_analyst_agent.agents.retrieval.sql import QueryError

LIGNES = 12_000


@pytest.fixture
def sources(tmp_path: Path) -> list:
    """`mesures` (12 000 relevés, dans un dossier au nom piégé) et `parc` (3 bornes)."""
    dossier = tmp_path / "l'atelier"
    dossier.mkdir()
    with duckdb.connect(str(dossier / "mesures.duckdb")) as connexion:
        connexion.execute(
            "CREATE TABLE releves AS SELECT i AS releve_id, i % 3 AS borne_id, "
            "TIMESTAMP '2025-01-01' + INTERVAL (i) MINUTE AS horodatage, i AS valeur "
            f"FROM range({LIGNES}) t(i)"
        )
        connexion.execute("CREATE VIEW recents AS SELECT * FROM releves WHERE valeur >= 11000")
    parc = tmp_path / "bornes.csv"
    parc.write_text("borne_id,ville\n0,Rouen\n1,Brest\n2,Lyon\n", encoding="utf-8")
    return [
        DuckDBSource(name="mesures", path=dossier / "mesures.duckdb"),
        FileSource(name="parc", path=parc),
    ]


@pytest.fixture
def croise(sources):
    croisement = ouvrir_le_croisement(sources, max_rows=100)
    yield croisement
    croisement.close()


def test_une_base_duckdb_est_lue_entiere_quel_que_soit_le_plafond(croise):
    resultat = croise.adapter.run(
        "SELECT COUNT(*), SUM(valeur) FROM mesures_releves r "
        "JOIN parc_bornes b ON b.borne_id = r.borne_id WHERE b.ville = 'Rouen'"
    )

    assert resultat.rows == [[4000, sum(range(0, LIGNES, 3))]]
    assert croise.tronquees == []


def test_une_vue_de_la_base_se_lit_aussi(croise):
    assert croise.adapter.run("SELECT COUNT(*) FROM mesures_recents").rows == [[1000]]


def test_les_dates_ont_le_type_que_le_schema_annonce(croise):
    """Recopiées par Python, elles devenaient du texte sous un schéma qui dit TIMESTAMP."""
    resultat = croise.adapter.run(
        "SELECT date_diff('hour', MIN(horodatage), MAX(horodatage)) FROM mesures_releves"
    )

    assert resultat.rows == [[199]]


def test_la_cle_entre_les_deux_sources_est_cherchee_sur_toutes_les_lignes(tmp_path, sources):
    """Une borne inconnue après la 100e ligne suffit à défaire la clé."""
    sources[1].path.write_text("borne_id,ville\n0,Rouen\n1,Brest\n", encoding="utf-8")
    croisement = ouvrir_le_croisement(sources, max_rows=100)
    try:
        assert all(not t.foreign_keys for t in croisement.adapter.schema().tables)
    finally:
        croisement.close()


@pytest.mark.parametrize(
    "requete",
    [
        "SELECT * FROM read_csv_auto('/etc/passwd')",
        "SELECT * FROM read_text('/etc/hostname')",
        "SELECT * FROM glob('/etc/*')",
        "SELECT * FROM read_csv_auto('http://127.0.0.1:9/x.csv')",
    ],
)
def test_ni_disque_ni_reseau_une_fois_la_base_attachee(croise, requete):
    with pytest.raises(QueryError, match=r"disabled|Permission"):
        croise.adapter.run(requete)


def test_la_base_attachee_reste_en_lecture_seule(croise):
    """Même en contournant le garde-fou du SQL : c'est l'attache qui refuse."""
    connexion = croise.adapter._adapter.connection
    for base in [r[0] for r in connexion.execute("SHOW DATABASES").fetchall()]:
        if base != "memory":
            with pytest.raises(duckdb.Error, match="read-only"):
                connexion.execute(f'DELETE FROM "{base}".main.releves')
    with pytest.raises(duckdb.Error):
        connexion.execute("SET enable_external_access=true")


def test_la_meme_base_sert_plusieurs_croisements_a_la_fois(sources):
    ouverts = [ouvrir_le_croisement(sources, max_rows=100) for _ in range(3)]
    try:
        for croisement in ouverts:
            compte = croisement.adapter.run("SELECT COUNT(*) FROM mesures_releves")
            assert compte.rows == [[LIGNES]]
    finally:
        for croisement in ouverts:
            croisement.close()


def test_une_table_recopiee_garde_son_plafond_et_le_dit(sources, monkeypatch):
    """La limite part dans la requête : le pilote Postgres rapatriait tout avant de couper."""
    demandes = []
    ouvrir = module.open_source

    def espionner(source):
        adaptateur = ouvrir(source)
        lancer = adaptateur.run
        adaptateur.run = lambda sql, **k: demandes.append(sql) or lancer(sql, **k)
        return adaptateur

    monkeypatch.setattr(module, "open_source", espionner)
    croisement = ouvrir_le_croisement(sources, max_rows=2)
    try:
        assert croisement.tronquees == ["parc_bornes"]
        assert croisement.adapter.run("SELECT COUNT(*) FROM parc_bornes").rows == [[2]]
    finally:
        croisement.close()
    assert demandes == ["SELECT * FROM bornes LIMIT 3"]

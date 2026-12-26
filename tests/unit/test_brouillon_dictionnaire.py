"""Le profil d'une source, le brouillon qu'on en tire, et le contrôle de couverture."""

import sys
from contextlib import closing

import brouillon_dictionnaire
import couverture_dictionnaires
import duckdb
import pytest
from brouillon_dictionnaire import DOUTE, Formulation, formuler, rediger
from couverture_dictionnaires import couvrir
from profil_source import a_plat, est_personnelle, formes, profiler
from pydantic_ai.models.test import TestModel

from data_analyst_agent.agents.retrieval.catalog import DuckDBSource, open_source

SEMIS = """
CREATE TABLE clients (client_id INTEGER, nom TEXT, courriel TEXT, suivi_par TEXT, canal TEXT);
INSERT INTO clients SELECT i, 'Durand' || i, 'p' || i || '@exemple.fr',
  CASE WHEN i % 2 = 0 THEN 'Camille Ferrand' ELSE 'Hugo Delmas' END,
  CASE WHEN i % 2 = 0 THEN 'WEB' ELSE 'MAG' END FROM range(1, 21) t(i);
CREATE TABLE commandes (code_cmd TEXT, client_id INTEGER, statut TEXT, total_ht DOUBLE,
  total_ttc DOUBLE, delai_jours INTEGER, livree_le DATE, note TEXT);
INSERT INTO commandes SELECT 'CMD-' || lpad(i::text, 3, '0'), 1 + i % 20,
  CASE WHEN i % 10 = 0 THEN 'ANN' ELSE 'LIV' END, 30 * i, 36 * i,
  CASE WHEN i % 7 = 0 THEN -1 ELSE i % 5 END,
  CASE WHEN i % 9 = 0 THEN DATE '1900-01-01' ELSE DATE '2025-01-01' + i::int END,
  CASE WHEN i % 4 = 0 THEN 'N/A' ELSE 'remarque numéro ' || i END FROM range(1, 61) t(i);
CREATE TABLE lignes (ligne_id INTEGER, code_cmd TEXT, montant DOUBLE);
INSERT INTO lignes SELECT 2 * i + k, 'CMD-' || lpad(i::text, 3, '0'), 10 * i * (k + 1)
  FROM range(1, 61) t(i), range(0, 2) u(k);
CREATE TABLE mouvements (mouvement_id INTEGER, sens TEXT, quantite INTEGER);
INSERT INTO mouvements SELECT i, CASE WHEN i % 3 = 0 THEN 'S' ELSE 'E' END,
  CASE WHEN i % 3 = 0 THEN -i ELSE i END FROM range(1, 41) t(i);
"""
PRIVEES = ("Durand", "@exemple.fr", "Ferrand", "Delmas")


@pytest.fixture
def source(tmp_path):
    chemin = tmp_path / "essai.duckdb"
    with closing(duckdb.connect(str(chemin))) as base:
        base.execute(SEMIS)
    return DuckDBSource(name="essai", path=chemin, description="Une base d'essai.")


@pytest.fixture
def profil(source):
    with closing(open_source(source)) as adapter:
        return profiler(adapter)


def _table(profil, nom):
    return next(t for t in profil.tables if t.nom == nom)


def test_les_valeurs_sentinelles_sont_vues_et_comptees(profil):
    commandes = _table(profil, "commandes")
    assert commandes.colonne("delai_jours").sentinelles == [("-1", 8)]
    assert commandes.colonne("livree_le").sentinelles == [("'1900-01-01'", 6)]
    assert commandes.colonne("note").sentinelles == [("'N/A'", 15)]


def test_une_colonne_signee_n_a_pas_de_sentinelle(profil):
    mouvements = _table(profil, "mouvements")
    assert mouvements.colonne("quantite").sentinelles == []
    assert mouvements.signees == [("quantite", "sens", ["S"], ["E"])]


def test_les_jointures_non_declarees_sont_verifiees_dans_les_donnees(profil):
    liens = [(t.nom, x.colonne, x.vers, x.declare) for t in profil.tables for x in t.liens]
    assert sorted(liens) == [
        ("commandes", "client_id", "clients", False),
        ("lignes", "code_cmd", "commandes", False),
    ]


def test_le_total_de_la_table_mere_et_la_taxe_sont_prouves(profil):
    egaux = [(x.mere, x.mesure, x.fille, x.detail) for x in profil.totaux if not x.differents]
    assert egaux == [("commandes", "total_ht", "lignes", "montant")]
    assert _table(profil, "commandes").taxes == [("total_ht", "total_ttc", 1.2)]


def test_aucune_donnee_personnelle_ne_sort(profil, source):
    clients = _table(profil, "clients")
    assert {c.nom for c in clients.colonnes if c.personnelle} == {"nom", "courriel", "suivi_par"}
    textes = [*rediger(profil, source, {}), repr(profil)]
    assert not [p for p in PRIVEES for t in textes if p in t]
    assert "`WEB` (10)" in textes[0]


@pytest.mark.parametrize(
    ("nom", "valeurs", "attendu"),
    [
        ("NomClient", [], True),
        ("contact", ["x"], True),
        ("mobile", [], True),
        ("client_id", ["12"], False),
        ("code_client", ["CLI-01"], False),
        ("technicien", ["Lea"], True),
        ("champ7", ["06 12 34 56 78", "01 23 45 67 89"], True),
        ("libelle", ["Peinture et finition", "Cadrage"], False),
    ],
)
def test_reconnaitre_une_colonne_personnelle(nom, valeurs, attendu):
    assert est_personnelle(nom, valeurs) is attendu


def test_formes_et_noms():
    assert formes(["CLI-01", "CLI-02", "CLI-03", "CLI-14"]) == ["CLI-nn"]
    assert formes(["2025-01", "2025-02", "2025-03", "2025-04"]) == ["AAAA-MM"]
    assert formes(["rue 1", "rue 2", "rue 3", "rue 4"]) == []
    assert a_plat("DateCréation") == "date_creation"


def test_le_brouillon_affirme_ce_qui_est_prouve_et_marque_le_reste(profil, source):
    texte, questions = rediger(profil, source, {})
    regles = texte.split("## Règles de calcul")[1].split("\n## ")[0].strip().splitlines()
    assert "AUCUN filtre" in regles[0]
    annulees = next(r for r in regles if "commandes.statut" in r)
    assert annulees.index("ne demande aucun filtre") < annulees.index(DOUTE) < annulees.index("ANN")
    signee = next(r for r in regles if "est signée" in r)
    assert DOUTE not in signee
    assert "delai_jours <> -1" in texte
    assert "sommer alors `montant`, jamais `total_ht`" in texte
    assert "vaut -1 sur 8 lignes" in questions
    assert DOUTE not in questions.split("\n\n", 2)[2]


def test_ce_que_dit_le_modele_est_toujours_a_confirmer(profil, source):
    reponse = {
        "ligne": "une commande | d'un client",
        "colonnes": {"statut": "état de la commande", "inventee": "rien"},
        "codes": {"statut": {"ANN": "annulée", "XXX": "inventé"}},
    }
    sens = formuler(profil, source, TestModel(custom_output_args=reponse))
    assert sens["commandes"].codes == {"statut": {"ANN": "annulée"}}
    texte, _ = rediger(profil, source, sens)
    assert f"Une ligne : une commande / d'un client ({DOUTE})." in texte
    assert f"état de la commande ({DOUTE})" in texte
    assert f"sens {DOUTE} : `ANN` = annulée" in texte
    assert "inventee" not in texte
    assert "XXX" not in texte


def test_le_modele_en_panne_n_empeche_pas_le_brouillon(profil, source, capsys):
    assert formuler(profil, source, TestModel(custom_output_args={"ligne": 3})) == {}
    assert "pas de formulation" in capsys.readouterr().err


def test_un_code_annule_reconnu_par_son_sens(profil, source):
    profil.tables = [_table(profil, "commandes")]
    profil.totaux = []
    statut = profil.tables[0].colonne("statut")
    statut.frequentes = [("4", 54), ("9", 6)]
    sens = {"commandes": Formulation(codes={"statut": {"9": "annulée"}})}
    assert "statut NOT IN ('9')" in rediger(profil, source, sens)[0]
    assert "NOT IN" not in rediger(profil, source, {})[0]


def _catalogue(source, dictionnaire=""):
    chemin = source.path.parent / "catalogue.yaml"
    chemin.write_text(
        f"sources:\n  - {{type: duckdb, name: essai, path: essai.duckdb{dictionnaire}}}\n"
    )
    return chemin


def test_la_commande_n_ecrase_jamais(source, monkeypatch, capsys):
    catalogue = _catalogue(source)
    args = ["brouillon_dictionnaire.py", str(catalogue), "essai", "--sans-modele"]
    monkeypatch.setattr(sys, "argv", args)
    assert brouillon_dictionnaire.main() == 0
    questions = source.path.parent / "dictionnaires" / "essai.questions.md"
    brouillon = questions.with_name("essai.brouillon.md")
    assert brouillon.read_text().startswith("# Dictionnaire — `essai`")
    brouillon.unlink()
    questions.write_text("relu à la main")
    assert brouillon_dictionnaire.main() == 1
    assert questions.read_text() == "relu à la main"
    assert not brouillon.exists()


def test_un_brouillon_couvre_toute_la_source(source, monkeypatch, capsys):
    with closing(open_source(source)) as adapter:
        profil, schema = profiler(adapter), adapter.schema()
    texte, _ = rediger(profil, source, {})
    assert couvrir(schema, texte, 8000).complete
    dossier = source.path.parent
    (dossier / "d.md").write_text(texte.replace("| `canal` |", "| canal |"))
    monkeypatch.setattr(sys, "argv", ["x", str(_catalogue(source, ", dictionary: d.md"))])
    assert couverture_dictionnaires.main() == 1
    assert "colonnes absentes : clients.canal" in capsys.readouterr().out


def test_la_couverture_nomme_ce_qui_manque_et_ce_qui_est_coupe(source):
    with closing(open_source(source)) as adapter:
        schema = adapter.schema()
    texte = "## `lignes`\n`ligne_id`, `code_cmd`\n## `mouvements`\n`sens` : E\n" + "x" * 90
    bilan = couvrir(schema, texte, 80)
    assert bilan.tables == ["clients", "commandes"]
    assert "lignes.montant" in bilan.colonnes
    assert "lignes.code_cmd" not in bilan.colonnes
    assert "commandes.code_cmd" in bilan.colonnes  # nommée, mais dans la section d'une autre
    assert "mouvements.sens = S" in bilan.codes
    assert bilan.coupees == ("`mouvements`",)

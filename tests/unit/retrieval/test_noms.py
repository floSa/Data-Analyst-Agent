"""Un nom cité dans la question : retrouvé avant la requête, exigé dans celle qui calcule."""

from pathlib import Path

import duckdb
import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from data_analyst_agent.agents.retrieval.agent import run_retrieval
from data_analyst_agent.agents.retrieval.catalog import DuckDBSource, open_source
from data_analyst_agent.agents.retrieval.noms import relier
from data_analyst_agent.config import Settings

CLIENTS = [
    "Cycles de la Rade",
    "Cyclables du Ponant",
    "Grand Braquet SA",
    "Le Dérailleur",
    "Roue Libre Rennes",
    *(f"Revendeur {lettres}" for lettres in ("Alpha", "Bravo", "Charlie", "Delta", "Echo")),
    *(f"Boutique {lettres}" for lettres in ("Foxtrot", "Golf", "Hotel", "India", "Juliette")),
    "Atelier Tours",
    "Comptoir Nivernais",
]
# Seize villes pour dix-sept clients : trop pour que le schéma les montre au modèle.
VILLES = ["Brest", "Quimper", "Toulouse", "Grenoble", "Rennes", "Paris", "Paris"]
VILLES += ["Nice", "Metz", "Caen", "Dijon", "Reims", "Nancy", "Pau", "Laval", "Tours", "Nevers"]


@pytest.fixture(scope="module")
def adapter(tmp_path_factory):
    chemin: Path = tmp_path_factory.mktemp("noms") / "ventes.duckdb"
    with duckdb.connect(str(chemin)) as base:
        base.execute(
            "CREATE TABLE clients (client_id INTEGER PRIMARY KEY, code_client TEXT, "
            "raison_sociale TEXT, ville TEXT, canal TEXT)"
        )
        base.execute(
            "CREATE TABLE commandes (commande_id INTEGER PRIMARY KEY, "
            "client_id INTEGER REFERENCES clients(client_id), montant INTEGER)"
        )
        base.execute("CREATE TABLE produits (produit_id INTEGER PRIMARY KEY, libelle TEXT)")
        for i, (nom, ville) in enumerate(zip(CLIENTS, VILLES, strict=True), 1):
            canal = "magasin" if i % 2 else "en ligne"
            base.execute(
                "INSERT INTO clients VALUES (?, ?, ?, ?, ?)", [i, f"CLI-{i:02}", nom, ville, canal]
            )
            base.execute("INSERT INTO commandes VALUES (?, ?, ?)", [i, i, i * 100])
        base.execute("INSERT INTO produits VALUES (1, 'Gravel Grand Raid'), (2, 'Tarif BASE')")
    source = open_source(DuckDBSource(name="ventes", path=chemin))
    yield source
    source.close()


def lier(question: str, adapter, dictionnaire: str = ""):
    return relier(question, adapter.schema(), adapter, dictionnaire)


@pytest.mark.parametrize(
    ("question", "valeur", "exact"),
    [
        ("Combien Cycles de la Rade nous a-t-il rapporté ?", "Cycles de la Rade", True),
        ("combien cycles de la rade nous a-t-il rapporté ?", "Cycles de la Rade", True),
        ("Quel chiffre avec Ciclables du Ponant ?", "Cyclables du Ponant", False),
        ("Combien Grand Braquet nous a-t-il rapporté ?", "Grand Braquet SA", True),
        ("Combien de commandes pour le derailleur ?", "Le Dérailleur", True),
        ("Le montant de Roue Libre Rennes ?", "Roue Libre Rennes", True),
        ("Que nous a rapporté Roue Libre ?", "Roue Libre Rennes", False),
        ("Combien de commandes à Quimper ?", "Quimper", True),
    ],
)
def test_le_nom_est_retrouve(question: str, valeur: str, exact: bool, adapter):
    (nom,) = lier(question, adapter).noms
    assert [c.valeur for c in nom.candidats] == [valeur]
    assert nom.exact is exact


def test_le_modele_recoit_la_valeur_et_ses_identifiants_jamais_la_liste(adapter):
    texte = lier("Combien Grand Braquet nous a-t-il rapporté ?", adapter).pour_le_modele()
    assert (
        "`clients.raison_sociale` = 'Grand Braquet SA' (client_id = 3, code_client = 'CLI-03')"
        in (texte)
    )
    assert not any(autre in texte for autre in CLIENTS if autre != "Grand Braquet SA")


@pytest.mark.parametrize(
    ("question", "texte"),
    [
        ("Combien Vélos du Soleil nous a-t-il rapporté ?", "Vélos du Soleil"),
        # La ville existe, pas le client.
        ("Combien de commandes le client Bike Center Paris a-t-il passées ?", "Bike Center Paris"),
    ],
)
def test_un_nom_absent_est_dit_introuvable(question: str, texte: str, adapter):
    (nom,) = lier(question, adapter).noms
    assert nom.texte == texte
    assert nom.candidats == ()
    assert "INTROUVABLE" in nom.pour_le_modele()


@pytest.mark.parametrize(
    "question",
    [
        "Combien de commandes tous clients confondus ?",  # « tous » n'est pas Tours
        "Quel est le CA TTC de septembre, en euros ?",
        "Combien de commandes en Septembre ou en Octobre ?",
        "Quel est le panier moyen ? Donne aussi le total.",
        "Combien de commandes le client CLI-05 a-t-il passées ?",
        "Combien de commandes au canal magasin ?",
        "COMBIEN DE COMMANDES PAR VILLE ?",
        "Et la base, elle est à jour ?",
        "Combien de passagers sur le Titanic ?",  # connu du catalogue
    ],
)
def test_rien_a_dire(question: str, adapter):
    assert lier(question, adapter, "Le jeu Titanic").noms == ()


def test_deux_lignes_du_meme_nom_sont_toutes_proposees(tmp_path: Path):
    chemin = tmp_path / "deux.duckdb"
    with duckdb.connect(str(chemin)) as base:
        base.execute("CREATE TABLE clients (id INTEGER, nom TEXT)")
        base.execute("CREATE TABLE fournisseurs (id INTEGER, nom TEXT)")
        base.execute("INSERT INTO clients VALUES (1, 'Vélo Nord')")
        base.execute("INSERT INTO fournisseurs VALUES (7, 'Vélo Nord')")
    source = open_source(DuckDBSource(name="deux", path=chemin))
    liens = lier("Combien nous doit Vélo Nord ?", source)
    assert {c.table for c in liens.noms[0].candidats} == {"clients", "fournisseurs"}
    assert "choisis d'après la question" in liens.pour_le_modele()
    assert liens.defaut("SELECT sum(id) FROM fournisseurs WHERE nom = 'Vélo Nord'", []) is None
    source.close()


TOTAL = "SELECT sum(montant) FROM commandes"
RADE = "Combien Cycles de la Rade nous a-t-il rapporté ?"


@pytest.mark.parametrize(
    ("question", "sql"),
    [
        (RADE, TOTAL),
        (RADE, f"{TOTAL} JOIN clients USING (client_id) WHERE code_client = 'CLI-15'"),
        (
            RADE,
            f"{TOTAL} JOIN clients USING (client_id) WHERE raison_sociale <> 'Cycles de la Rade'",
        ),
        (RADE, f"{TOTAL} JOIN clients USING (client_id) WHERE raison_sociale LIKE '%'"),
        # Le bon mot, dans la mauvaise table.
        (
            "Combien Grand Braquet nous a-t-il rapporté ?",
            "SELECT count(*) FROM produits WHERE libelle = 'Gravel Grand Raid'",
        ),
        ("Combien Vélos du Soleil nous a-t-il rapporté ?", TOTAL),
        ("Combien de commandes à Quimper ?", "SELECT count(*) FROM commandes"),
    ],
)
def test_un_calcul_qui_ignore_le_nom_est_vu(question: str, sql: str, adapter):
    assert lier(question, adapter).defaut(sql, [[1]]) is not None


@pytest.mark.parametrize(
    ("question", "sql"),
    [
        (
            RADE,
            f"{TOTAL} JOIN clients USING (client_id) WHERE raison_sociale = 'Cycles de la Rade'",
        ),
        (
            RADE,
            f"{TOTAL} JOIN clients c USING (client_id) WHERE lower(c.raison_sociale) LIKE '%rade%'",
        ),
        (RADE, f"{TOTAL} JOIN clients USING (client_id) WHERE code_client IN ('CLI-01')"),
        (RADE, f"{TOTAL} WHERE client_id = 1"),
        (
            RADE,
            f"{TOTAL} WHERE client_id = (SELECT client_id FROM clients WHERE client_id = 1)",
        ),
        # Lire n'est pas calculer.
        (RADE, "SELECT raison_sociale FROM clients"),
        # Chercher un nom absent : le zéro répond.
        (
            "Combien Vélos du Soleil nous a-t-il rapporté ?",
            f"{TOTAL} JOIN clients USING (client_id) WHERE raison_sociale ILIKE '%soleil%'",
        ),
        # La ville précise le client, elle ne s'ajoute pas au filtre.
        ("Combien de commandes Le Dérailleur, à Grenoble ?", f"{TOTAL} WHERE client_id = 4"),
        ("Combien de commandes au canal magasin ?", TOTAL),
        (RADE, "ceci n'est pas du SQL ("),
    ],
)
def test_faux_positifs(question: str, sql: str, adapter):
    assert lier(question, adapter).defaut(sql, [[1]]) is None


def test_un_classement_qui_affiche_le_nom_n_est_pas_fautif(adapter):
    sql = "SELECT raison_sociale, sum(montant) FROM clients NATURAL JOIN commandes GROUP BY 1"
    liens = lier("Quel est le rang de Cycles de la Rade ?", adapter)
    assert liens.defaut(sql, adapter.run(sql).rows) is None


def repondre(question: str, etapes: list, adapter):
    reste = list(etapes)
    recus: list[str] = []

    def modele(messages, info):
        recus.append(str(messages[-1].parts))
        etape = reste.pop(0)
        appel = etape.startswith("SELECT")
        part = ToolCallPart("run_sql", {"query": etape}) if appel else TextPart(etape)
        return ModelResponse(parts=[part])

    sortie = run_retrieval(
        question,
        adapter=adapter,
        model=FunctionModel(modele),
        settings=Settings(_env_file=None),
    )
    assert not reste
    return sortie, recus


def test_la_requete_corrigee_sert_le_bon_chiffre(adapter):
    sortie, recus = repondre(
        RADE, [TOTAL, "13 600 €.", f"{TOTAL} WHERE client_id = 1", "100 €."], adapter
    )
    assert "client_id = 1" in recus[0]
    assert "ne filtre pas dessus" in recus[2]
    assert sortie.result.rows == [[100]]
    assert sortie.avertissement == ""


def test_s_il_insiste_l_avertissement_accompagne_le_chiffre(adapter):
    sortie, _ = repondre(RADE, [TOTAL, "13 600 €.", "13 600 €, vraiment."], adapter)
    assert "ne filtre pas sur « Cycles de la Rade »" in sortie.avertissement


def test_un_nom_introuvable_ne_garde_pas_le_total(adapter):
    question = "Combien Vélos du Soleil nous a-t-il rapporté ?"
    sortie, _ = repondre(question, [TOTAL, "13 600 €.", "Ce nom est introuvable."], adapter)
    assert sortie.result is None
    assert sortie.avertissement == ""
    assert sortie.grounded

    sortie, _ = repondre(question, [TOTAL, "13 600 €.", "13 600 €."], adapter)
    assert "« Vélos du Soleil » est introuvable" in sortie.avertissement


def test_introuvable_sans_requete_est_une_reponse_fondee(adapter):
    sortie, _ = repondre("Combien doit Vélos du Soleil ?", ["Ce nom est introuvable."], adapter)
    assert sortie.grounded


def test_une_colonne_trop_longue_n_autorise_pas_a_dire_introuvable(adapter, monkeypatch):
    monkeypatch.setattr("data_analyst_agent.agents.retrieval.noms.MAX_LIBELLES", 5)
    assert lier("Combien Vélos du Soleil nous a-t-il rapporté ?", adapter).noms == ()

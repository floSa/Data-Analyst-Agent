"""Un nom cité dans la question est retrouvé dans la source avant la requête."""

from pathlib import Path

import duckdb
import pytest
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from data_analyst_agent.agents.retrieval import noms
from data_analyst_agent.agents.retrieval.agent import run_retrieval
from data_analyst_agent.agents.retrieval.catalog import DuckDBSource, open_source
from data_analyst_agent.agents.retrieval.noms import cite_un_nom, relier
from data_analyst_agent.agents.retrieval.sql import PostgresAdapter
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
        # La consigne que le code ajoute à une prédiction par lot (`correspondance.consigne_sql`).
        "les commandes de septembre\nRenvoie une ligne par individu.\nAjoute un identifiant.",
        # L'entreprise elle-même, au nom voisin d'un client.
        "Combien de commandes les Cycles du Ponant ont-ils reçues ?",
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
    source.close()


def repondre(question: str, etapes: list, adapter, consigne: str = ""):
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
        consigne=consigne,
    )
    assert not reste
    return sortie, recus


def test_le_modele_recoit_le_nom_avant_d_ecrire_sa_requete(adapter):
    requete = "SELECT sum(montant) FROM commandes WHERE client_id = 1"
    question = "Combien Cycles de la Rade nous a-t-il rapporté ?"
    sortie, recus = repondre(question, [requete, "100 €."], adapter)
    assert "client_id = 1, code_client = 'CLI-01'" in recus[0]
    assert sortie.result.rows == [[100]]


def test_introuvable_sans_requete_est_une_reponse_fondee(adapter):
    sortie, _ = repondre("Combien doit Vélos du Soleil ?", ["Ce nom est introuvable."], adapter)
    assert sortie.grounded


def test_une_colonne_trop_longue_n_autorise_pas_a_dire_introuvable(adapter, monkeypatch):
    monkeypatch.setattr("data_analyst_agent.agents.retrieval.noms.MAX_LIBELLES", 5)
    assert lier("Combien Vélos du Soleil nous a-t-il rapporté ?", adapter).noms == ()


class Compteur:
    """Un adaptateur qui se laisse garder en mémoire, et compte les lectures de libellés."""

    dialect = "duckdb"

    def __init__(self, source, base: str):
        self.source, self.cle_de_memoire, self.lectures = source, base, 0
        self.ajout: list[list] = []

    def schema(self):
        return self.source.schema()

    def run(self, requete, max_rows=200):
        resultat = self.source.run(requete, max_rows)
        if requete.startswith('SELECT "raison_sociale", count'):
            self.lectures += 1
            resultat.rows += self.ajout
        return resultat


@pytest.fixture
def horloge(monkeypatch):
    instant = [1000.0]
    monkeypatch.setattr(noms.time, "monotonic", lambda: instant[0])
    monkeypatch.setattr(noms, "_memoire", {})
    return instant


QUESTION = "Combien Cycles de la Rade nous a-t-il rapporté ?"


def test_les_libelles_sont_gardes_puis_relus(adapter, horloge):
    source = Compteur(adapter, "base-a")
    premiers = lier(QUESTION, source)
    assert lier(QUESTION, source) == premiers == lier(QUESTION, adapter)
    assert source.lectures == 1
    horloge[0] += noms.MEMOIRE_S
    assert lier(QUESTION, source) == premiers
    assert source.lectures == 2
    assert len(noms._memoire) == 1


def test_une_base_ne_sert_jamais_a_une_autre(adapter, horloge):
    a, b = Compteur(adapter, "base-a"), Compteur(adapter, "base-b")
    a.ajout = [["Cycles Secrets", 1]]
    assert lier("Combien de commandes pour Cycles Secrets ?", a).noms[0].candidats
    assert not lier("Combien de commandes pour Cycles Secrets ?", b).noms[0].candidats
    assert b.lectures == 1


def test_un_nom_ajoute_depuis_n_est_pas_dit_introuvable(adapter, horloge):
    source = Compteur(adapter, "base-a")
    lier(QUESTION, source)
    source.ajout = [["Vélos du Soleil", 1]]
    (nom,) = lier("Combien Vélos du Soleil nous a-t-il rapporté ?", source).noms
    assert [c.valeur for c in nom.candidats] == ["Vélos du Soleil"]
    assert source.lectures == 2


def test_un_fichier_n_est_pas_garde(adapter, horloge):
    lier(QUESTION, adapter)
    assert noms._memoire == {}


def test_la_cle_de_postgres_masque_le_mot_de_passe():
    source = PostgresAdapter.from_dsn("postgresql+pg8000://lecteur:secret@hote:5432/ventes")
    assert source.cle_de_memoire == "postgresql+pg8000://lecteur:***@hote:5432/ventes"


@pytest.mark.parametrize(
    ("question", "attendu"),
    [
        ("Combien Le Guidon Nantais nous a-t-il rapporté ?", True),
        ("Combien Cyclomarket nous a-t-il rapporté ?", True),
        ("C'est quoi la source Ventes ?", False),
        ("Que contient le Titanic, en Septembre ?", False),
        ("Quelles données as-tu ?", False),
        ("Le CA TTC, ça veut dire quoi ?", False),
    ],
)
def test_un_nom_etranger_au_catalogue(question: str, attendu: bool):
    assert cite_un_nom(question, "ventes : les commandes. titanic : les passagers.") is attendu


LISTE = "SELECT DISTINCT code_client FROM clients"
PAR_CODE = "SELECT client_id, sum(montant) FROM commandes GROUP BY 1"
SOLEIL = "Combien Vélos du Soleil nous a-t-il rapporté ?"


def test_une_liste_de_codes_n_est_pas_une_reponse(adapter):
    sortie, _ = repondre(SOLEIL, [LISTE, "Voici les codes."], adapter)
    assert sortie.summary.startswith("« Vélos du Soleil » est introuvable dans cette source")
    assert sortie.result is None
    assert sortie.grounded


def test_un_resultat_vide_dit_quel_nom_manque(adapter):
    vide = "SELECT * FROM clients WHERE raison_sociale = 'Vélos du Soleil'"
    sortie, _ = repondre(SOLEIL, [vide, "Rien."], adapter)
    assert "« Vélos du Soleil » est introuvable" in sortie.summary


def test_un_tableau_calcule_est_garde_avec_un_avertissement(adapter):
    """« Le chiffre par mois au Japon » : le nom peut n'être qu'un détail de la question."""
    sortie, _ = repondre(SOLEIL, [PAR_CODE, "Par client."], adapter)
    assert len(sortie.result.rows) == len(CLIENTS)
    assert "« Vélos du Soleil » est introuvable" in sortie.avertissement


@pytest.mark.parametrize(
    ("question", "requete"),
    [
        (SOLEIL, "SELECT count(*) FROM clients"),  # une ligne : la phrase du modèle répond
        ("Quels clients avons-nous ?", LISTE),
        ("Donne à Julie la liste des codes client", LISTE),
        ("Compare Vélos du Soleil et Cycles de la Rade", LISTE),
    ],
)
def test_le_tableau_reste_quand_il_repond(question: str, requete: str, adapter):
    sortie, _ = repondre(question, [requete, "Voici."], adapter)
    assert sortie.summary == "Voici."
    assert sortie.result is not None
    assert sortie.avertissement == ""


def test_au_plafond_sans_requete_reussie_le_nom_est_dit_introuvable(adapter):
    modele = FunctionModel(
        lambda messages, info: ModelResponse(parts=[ToolCallPart("run_sql", {"query": "SELECT x"})])
    )
    arguments = {"adapter": adapter, "model": modele, "settings": Settings(_env_file=None)}
    assert "introuvable" in run_retrieval(SOLEIL, **arguments).summary
    with pytest.raises(UsageLimitExceeded):
        run_retrieval("Combien de commandes ?", **arguments)


# Les mots que `correspondance.consigne_sql` ajoute à la demande, avec une colonne à majuscule.
CONSIGNE = (
    "\nRenvoie une ligne par individu, colonnes de la source :\n  p.Pclass AS pclass\n"
    "Le nombre de lignes reste celui de la demande."
)


def test_la_consigne_est_lue_par_le_modele_mais_pas_fouillee(tmp_path: Path):
    chemin = tmp_path / "ponts.duckdb"
    with duckdb.connect(str(chemin)) as base:
        base.execute("CREATE TABLE ponts (id INTEGER, nom TEXT)")
        base.execute("INSERT INTO ponts VALUES (1, 'Source'), (2, 'Individu')")
    source = open_source(DuckDBSource(name="ponts", path=chemin))
    _, recus = repondre("les ponts", ["SELECT id FROM ponts", "Voici."], source, CONSIGNE)
    source.close()
    assert "p.Pclass AS pclass" in recus[0]
    assert "Noms de la question" not in recus[0]


def test_le_mot_nombre_de_la_consigne_ne_fait_pas_attendre_un_chiffre(adapter):
    """« Prédis pour Zorglub » attend des lignes : la consigne dit « nombre », pas la demande."""
    sortie, _ = repondre("Prédis pour Zorglub", [LISTE, "Voici."], adapter, CONSIGNE)
    assert sortie.result is not None
    assert sortie.summary == "Voici."

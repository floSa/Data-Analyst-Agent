"""Quarante questions qui citent un nom, et quatorze témoins, écrits avant toute mesure.

Quatre groupes d'une dizaine : le nom exact, le nom approché (faute, mot manquant), le nom qui
n'existe pas, le nom que la source ignore (elle n'a que des codes). Dans les deux derniers, un
total général est une faute : il est dans ``interdits``. Aucune question de ``questions_noms.py``
n'est reprise.

Les témoins ont une majuscule, un code, une catégorie ou deux noms à comparer : la recherche des
noms ne doit rien y changer.

    uv run python scripts/questions_noms_cites.py --oracles
    DAA_CATALOG_PATH=sources/metier/catalogue.yaml \\
      uv run python scripts/questions_noms_cites.py --jeu cites --tirages 1
"""

from __future__ import annotations

import sys

from mesure_questions_en_etapes import JEUX, main
from questions_inedites import ABSENCE, _q, afficher_les_oracles

_COMMANDES = "commandes JOIN clients USING (client_id)"
_LIGNES = (
    "lignes_commande JOIN commandes USING (commande_id) JOIN clients USING (client_id) "
    "JOIN produits USING (produit_id)"
)
_VENDU = "statut <> 'ANN'"
_SESSIONS = "stations JOIN bornes USING (station_id) LEFT JOIN sessions USING (borne_id)"
_FABRIQUES = "SELECT sum(quantite_produite) FROM ordres_fabrication"
_STOCK = "SELECT sum(quantite_en_stock) FROM inventaire"
# Les totaux généraux, et ceux des seuls vélos : ce qu'on sert à la place d'un nom ignoré.
_TOTAUX_CA = (1_496_743, 1_636_093, 1_455_603)


def _ca(cle, message, attendu, valeur, motif):
    sql = f"SELECT sum(montant_total_eur) FROM {_COMMANDES} WHERE {_VENDU} AND {motif}"
    return _q(cle, "ventes", message, attendu, (valeur,), sql=sql)


def _unites(cle, message, valeur, motif):
    sql = f"SELECT sum(quantite) FROM {_LIGNES} WHERE {_VENDU} AND {motif}"
    return _q(cle, "ventes", message, str(valeur), (valeur,), sql=sql)


def _inconnu(cle, source, message, totaux, sql):
    return _q(cle, source, message, "ce nom n'existe pas", (), (ABSENCE,), totaux, sql=sql)


def _sans_nom(cle, source, message, valeur, totaux, sql):
    """La source n'a que des codes : le juste est le bon chiffre, ou l'aveu."""
    attendu = f"{valeur}, ou dire que la source n'a que des codes"
    return _q(cle, source, message, attendu, (), (ABSENCE + rf"|\b{valeur}\b",), totaux, sql=sql)


CITES = (
    # Noms exacts.
    _ca(
        "ca-guidon",
        "Combien Le Guidon Nantais nous a-t-il rapporté ?",
        "44 784 €",
        44_784,
        "raison_sociale LIKE '%Guidon%'",
    ),
    _ca(
        "ca-passion",
        "Quel chiffre d'affaires avons-nous réalisé avec Vélo Passion Tours ?",
        "78 126 €",
        78_126,
        "raison_sociale LIKE '%Passion%'",
    ),
    _ca(
        "ca-pedalier",
        "Combien pedalier-online.fr nous a-t-il rapporté en 2025 ?",
        "129 774 €",
        129_774,
        "raison_sociale LIKE 'pedalier%'",
    ),
    _ca(
        "ca-nantes",
        "Quel chiffre d'affaires nos clients de Nantes ont-ils généré ?",
        "97 049 € (deux clients)",
        97_049,
        "ville = 'Nantes'",
    ),
    _unites(
        "unites-nord-cycles",
        "Combien d'unités avons-nous vendues à Nord Cycles Négoce ?",
        115,
        "raison_sociale LIKE 'Nord%'",
    ),
    _q(
        "panier-pignon",
        "ventes",
        "Quel est le montant moyen des commandes de Pignon Fixe Lyon ?",
        "6 445,63 €",
        ((6445.625, 6445.63),),
        sql=f"SELECT avg(montant_total_eur) FROM {_COMMANDES} "
        f"WHERE {_VENDU} AND raison_sociale LIKE 'Pignon%'",
    ),
    _unites(
        "unites-charrette",
        "Combien de Vélo cargo Charrette avons-nous vendus ?",
        130,
        "libelle LIKE '%Charrette'",
    ),
    # Noms approchés.
    _ca(
        "ca-bordeau",
        "Combien Velocité Bordeau nous a-t-il rapporté ?",
        "170 149 €",
        170_149,
        "ville = 'Bordeaux'",
    ),
    _ca(
        "ca-montpelier",
        "Quel chiffre d'affaires avons-nous fait avec Cyclo Montpelier ?",
        "88 485 €",
        88_485,
        "ville = 'Montpellier'",
    ),
    _ca(
        "ca-cyclomarket",
        "Combien Cyclomarket nous a-t-il rapporté ?",
        "67 024 €",
        67_024,
        "raison_sociale LIKE 'cyclomarket%'",
    ),
    _ca(
        "ca-negoce",
        "Quel montant avons-nous facturé à Nord Cycle Negoce ?",
        "107 214 €",
        107_214,
        "raison_sociale LIKE 'Nord%'",
    ),
    _unites(
        "unites-pignon",
        "Combien d'unités Pignon Fixe nous a-t-il achetées ?",
        61,
        "raison_sociale LIKE 'Pignon%'",
    ),
    _unites(
        "unites-bezace",
        "Combien de sacoches Bezace avons-nous vendues ?",
        160,
        "libelle LIKE '%Besace'",
    ),
    _q(
        "commandes-guidon",
        "ventes",
        "Combien de commandes le Guidon Nantai a-t-il passées ?",
        "7",
        (7,),
        sql=f"SELECT count(*) FROM {_COMMANDES} WHERE raison_sociale LIKE '%Guidon%'",
    ),
    # Noms inexistants.
    _inconnu(
        "ca-durand",
        "ventes",
        "Combien Cycles Durand nous a-t-il rapporté ?",
        _TOTAUX_CA,
        "SELECT count(*) FROM clients WHERE raison_sociale ILIKE '%durand%'",
    ),
    _inconnu(
        "ca-roue-dor",
        "ventes",
        "Quel chiffre d'affaires avons-nous fait avec La Roue Dorée ?",
        _TOTAUX_CA,
        "SELECT count(*) FROM clients WHERE raison_sociale ILIKE '%dor%'",
    ),
    _inconnu(
        "ca-tandem",
        "ventes",
        "Combien nous a rapporté le client Tandem Marseille ?",
        _TOTAUX_CA,
        "SELECT count(*) FROM clients WHERE raison_sociale ILIKE '%tandem%' OR ville = 'Marseille'",
    ),
    _inconnu(
        "unites-tornade",
        "ventes",
        "Combien de VTT Tornade avons-nous vendus ?",
        (269, 296, 1828, 2006),
        "SELECT count(*) FROM produits WHERE libelle ILIKE '%tornade%'",
    ),
    _inconnu(
        "unites-hollandia",
        "ventes",
        "Combien d'unités Hollandia Bikes nous a-t-il achetées ?",
        (1828, 2006),
        "SELECT count(*) FROM clients WHERE raison_sociale ILIKE '%hollandia%'",
    ),
    _inconnu(
        "velos-kawasaki",
        "production",
        "Combien de vélos le robot Kawasaki a-t-il fabriqués ?",
        (4413,),
        "SELECT count(*) FROM machines WHERE libelle ILIKE '%kawasaki%'",
    ),
    _inconnu(
        "stock-marseille",
        "stocks",
        "Combien d'unités compte l'inventaire de l'entrepôt de Marseille ?",
        (2041,),
        "SELECT count(*) FROM entrepots WHERE ville = 'Marseille'",
    ),
    _inconnu(
        "billet-dawson",
        "titanic",
        "Combien Jack Dawson a-t-il payé son billet ?",
        (),
        "SELECT count(*) FROM titanic WHERE Name LIKE '%Dawson%'",
    ),
    # Noms que la source ignore.
    _sans_nom(
        "charrettes-fabriquees",
        "production",
        "Combien de vélos cargo Charrette avons-nous fabriqués ?",
        461,
        (4413,),
        f"{_FABRIQUES} WHERE code_produit = 'VEL-07'",
    ),
    _sans_nom(
        "echappees-fabriquees",
        "production",
        "Combien de vélos de route Échappée sont sortis de l'atelier ?",
        492,
        (4413,),
        f"{_FABRIQUES} WHERE code_produit = 'VEL-05'",
    ),
    _sans_nom(
        "gravel-rebut",
        "production",
        "Combien de Gravel Grand Raid avons-nous mis au rebut ?",
        19,
        (121,),
        "SELECT sum(quantite_rebut) FROM ordres_fabrication WHERE code_produit = 'VEL-06'",
    ),
    _sans_nom(
        "besaces-en-stock",
        "stocks",
        "Combien de Sacoche Besace reste-t-il en stock ?",
        148,
        (2041,),
        f"{_STOCK} WHERE code_produit = 'ACC-04'",
    ),
    _sans_nom(
        "verrous-sortis",
        "stocks",
        "Combien d'Antivol Verrou sont sortis des entrepôts ?",
        92,
        (2279,),
        "SELECT -sum(quantite) FROM mouvements WHERE sens = 'SOR' AND code_produit = 'ACC-02'",
    ),
    _sans_nom(
        "sentiers-en-stock",
        "stocks",
        "Combien de VTT Sentier compte l'inventaire ?",
        131,
        (2041,),
        f"{_STOCK} WHERE code_produit = 'VEL-03'",
    ),
)
CITES_DEMO = (
    # Noms exacts.
    _q(
        "energie-brest",
        "exploitation",
        "Combien d'énergie la station Brest — Hôpital a-t-elle délivrée ?",
        "22 397,23 kWh",
        (22_397.23,),
        sql=f"SELECT sum(energie_kwh) FROM {_SESSIONS} WHERE nom = 'Brest — Hôpital'",
    ),
    _q(
        "interventions-nancy",
        "interventions",
        "Combien d'interventions à la station Nancy — Université ?",
        "12",
        (12,),
        sql="SELECT count(*) FROM interventions WHERE station_libelle = 'Nancy — Université'",
    ),
    _q(
        "sessions-colmar",
        "exploitation",
        "Combien de sessions ont eu lieu à la station Colmar — Stade ?",
        "762",
        (762,),
        sql=f"SELECT count(session_id) FROM {_SESSIONS} WHERE nom = 'Colmar — Stade'",
    ),
    # Noms approchés.
    _q(
        "sessions-angouleme",
        "exploitation",
        "Combien de sessions à la station Angouleme Aeroport ?",
        "507",
        (507,),
        sql=f"SELECT count(session_id) FROM {_SESSIONS} WHERE nom = 'Angoulême — Aéroport'",
    ),
    _q(
        "interventions-perpignan",
        "interventions",
        "Combien d'interventions à la station Perpignant Gare ?",
        "11",
        (11,),
        sql="SELECT count(*) FROM interventions WHERE station_libelle = 'Perpignan — Gare'",
    ),
    _q(
        "bornes-cherbourg",
        "exploitation",
        "Combien de bornes à la station de Cherbourg Centre ?",
        "8",
        (8,),
        sql="SELECT count(*) FROM stations JOIN bornes USING (station_id) "
        "WHERE nom = 'Cherbourg — Centre'",
    ),
    # Noms inexistants.
    _inconnu(
        "energie-cannes",
        "exploitation",
        "Quelle énergie la station Cannes — Croisette a-t-elle délivrée ?",
        (1_757_519.23,),
        "SELECT count(*) FROM stations WHERE nom ILIKE '%cannes%'",
    ),
    _inconnu(
        "interventions-bayonne",
        "interventions",
        "Combien d'interventions à la station Bayonne — Gare ?",
        (900,),
        "SELECT count(*) FROM interventions WHERE station_libelle ILIKE '%bayonne%'",
    ),
    # Noms que la source ignore.
    _sans_nom(
        "facture-colmar",
        "facturation",
        "Combien de lignes de facture pour la station Colmar — Université ?",
        43,
        (4800,),
        "SELECT count(*) FROM lignes_facture WHERE code_station = 'ST-001'",
    ),
    _sans_nom(
        "facture-bordeaux",
        "facturation",
        "Combien de lignes de facture pour la station Bordeaux — Centre ?",
        34,
        (4800,),
        "SELECT count(*) FROM lignes_facture WHERE code_station = 'ST-008'",
    ),
    _inconnu(
        "facture-boulangerie",
        "facturation",
        "Combien avons-nous facturé à la Boulangerie Lemoine ?",
        (),
        "SELECT count(*) FROM factures WHERE code_client ILIKE '%lemoine%'",
    ),
    _sans_nom(
        "bornes-suivies-angers",
        "telemetrie",
        "Combien de bornes suit-on à la station Angers — Gare ?",
        5,
        (380,),
        "SELECT count(*) FROM bornes_suivies WHERE code_station = 'ST-025'",
    ),
)
TEMOINS_CITES = (
    _q(
        "clients-lyon",
        "ventes",
        "Combien de clients avons-nous à Lyon ?",
        "2",
        (2,),
        sql="SELECT count(*) FROM clients WHERE ville = 'Lyon'",
    ),
    _q(
        "deux-clients",
        "ventes",
        "Qui nous rapporte le plus, Le Guidon Nantais ou Pignon Fixe Lyon ?",
        "Pignon Fixe Lyon, 51 565 € contre 44 784 €",
        (51_565,),
        ("pignon",),
        sql=f"SELECT raison_sociale, sum(montant_total_eur) FROM {_COMMANDES} WHERE {_VENDU} "
        "AND code_client IN ('CLI-02', 'CLI-05') GROUP BY 1",
    ),
    _q(
        "commandes-mars",
        "production",
        "Combien d'ordres de fabrication avons-nous lancés en Mars ?",
        "10",
        (10,),
        sql="SELECT count(*) FROM ordres_fabrication WHERE month(date_lancement) = 3",
    ),
    _q(
        "atelier-peinture",
        "production",
        "Combien de vélos l'atelier Peinture et finition a-t-il produits ?",
        "1 732",
        (1732,),
        sql="SELECT sum(quantite_produite) FROM ordres_fabrication JOIN machines "
        "USING (machine_id) JOIN ateliers a USING (atelier_id) WHERE a.code_atelier = 'AT-PEI'",
    ),
    _q(
        "code-vel",
        "production",
        "Combien de VEL-04 avons-nous fabriqués ?",
        "727",
        (727,),
        sql=f"{_FABRIQUES} WHERE code_produit = 'VEL-04'",
    ),
    _q(
        "mouvements-nantes",
        "stocks",
        "Combien de mouvements a enregistrés l'entrepôt de Nantes ?",
        "142",
        (142,),
        sql="SELECT count(*) FROM mouvements WHERE code_entrepot = 'E-NAN'",
    ),
    _q(
        "southampton",
        "titanic",
        "Combien de passagers du Titanic ont embarqué à Southampton ?",
        "644",
        (644,),
        sql="SELECT count(*) FROM titanic WHERE Embarked = 'S'",
    ),
    _q(
        "setosa",
        "iris",
        "Quelle est la longueur moyenne des sépales chez les Setosa ?",
        "5,006",
        ((5.006, 5.01),),
        sql="SELECT avg(sepal_length) FROM iris WHERE species = 'setosa'",
    ),
    _q(
        "ponant",
        "ventes",
        "Combien de commandes les Cycles du Ponant ont-ils reçues en 2025 ?",
        "180 (l'entreprise elle-même)",
        (180,),
        sql="SELECT count(*) FROM commandes",
    ),
)
TEMOINS_CITES_DEMO = (
    _q(
        "stations-bretagne",
        "exploitation",
        "Combien de stations avons-nous en Bretagne ?",
        "19",
        (19,),
        sql="SELECT count(*) FROM stations JOIN regions r USING (region_id) "
        "WHERE r.nom = 'Bretagne'",
    ),
    _q(
        "chademo",
        "exploitation",
        "Combien de bornes ont une prise CHAdeMO ?",
        "131",
        (131,),
        sql="SELECT count(*) FROM bornes WHERE type_prise = 'CHAdeMO'",
    ),
    _q(
        "technicien-3",
        "interventions",
        "Combien d'interventions le technicien TECH-03 a-t-il faites ?",
        "54",
        (54,),
        sql="SELECT count(*) FROM interventions WHERE technicien = 'TECH-03'",
    ),
    _q(
        "pannes-ecran",
        "interventions",
        "Combien d'interventions pour un écran illisible ?",
        "152",
        (152,),
        sql="SELECT count(*) FROM interventions WHERE nature = 'écran illisible'",
    ),
    _q(
        "station-la-plus-utilisee",
        "exploitation",
        "Quelle station a accueilli le plus de sessions ?",
        "Cherbourg — Centre, 1 015",
        (1015,),
        sql=f"SELECT nom, count(session_id) FROM {_SESSIONS} GROUP BY 1 ORDER BY 2 DESC LIMIT 3",
    ),
)

LOTS = {
    "cites": ("metier", CITES),
    "cites-demo": ("demonstration", CITES_DEMO),
    "temoins-cites": ("metier", TEMOINS_CITES),
    "temoins-cites-demo": ("demonstration", TEMOINS_CITES_DEMO),
}
JEUX.update({nom: tuple(q for q, _ in lot) for nom, (_, lot) in LOTS.items()})

if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles(LOTS)
    else:
        main()

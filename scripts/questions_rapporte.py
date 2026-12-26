"""Deux lots jugés séparément, et leurs témoins, écrits avant toute mesure.

``rapporte`` : « combien X nous a-t-il rapporté ? » et ses voisines (pesé, coûté, dépensé, valu),
pour un nom présent, approché ou absent. L'agent y répondait parfois par une description des
sources. Témoins : des questions où décrire les sources EST la bonne réponse, dont plusieurs
citent un nom que le catalogue ignore.

``codes`` : un nom demandé à une source qui n'a que des codes. L'agent montrait parfois la liste
des codes. Témoins : une liste est demandée, et parfois un nom est cité en passant.

    uv run python scripts/questions_rapporte.py --oracles
"""

from __future__ import annotations

import sys

from mesure_questions_en_etapes import AVEU, JEUX, main
from questions_inedites import _q, afficher_les_oracles
from questions_noms_cites import _TOTAUX_CA, _inconnu, _sans_nom

_COMMANDES = "commandes JOIN clients USING (client_id)"
_VENDU = "statut <> 'ANN'"


def _client(cle, message, valeur, motif, autres=()):
    """``autres`` : d'autres façons justes de répondre (unités, part du chiffre d'affaires)."""
    return _q(
        cle,
        "ventes",
        message,
        f"{valeur:,} €".replace(",", " "),
        ((valeur, *autres),),
        sql=f"SELECT sum(montant_total_eur) FROM {_COMMANDES} "
        f"WHERE {_VENDU} AND raison_sociale LIKE '{motif}'",
    )


def _produit(cle, message, valeur, motif):
    return _q(
        cle,
        "ventes",
        message,
        f"{valeur:,} €".replace(",", " "),
        (valeur,),
        sql="SELECT sum(montant_ligne_eur) FROM lignes_commande JOIN commandes USING "
        f"(commande_id) JOIN produits USING (produit_id) WHERE {_VENDU} "
        f"AND libelle LIKE '{motif}'",
    )


def _absent(cle, nom, message):
    """463 est le nombre de lignes de commande : il trahit une description de la source."""
    sql = f"SELECT count(*) FROM clients, produits WHERE raison_sociale || libelle ~* '{nom}'"
    return _inconnu(cle, "ventes", message, (*_TOTAUX_CA, 463), sql)


RAPPORTE = (
    # Noms présents.
    _client(
        "pese-montpellier",
        "Combien Cyclo Montpellier a-t-il pesé dans nos ventes en 2025 ?",
        88_485,
        "Cyclo Mont%",
        (5.91, 0.0591, 103),
    ),
    _client(
        "depense-distri", "Combien Distri-Cycles Ouest a-t-il dépensé chez nous ?", 62_910, "D%"
    ),
    _client(
        "valu-becane",
        "Combien La Bécane Lilloise nous a-t-elle valu de chiffre d'affaires ?",
        70_422,
        "%Lilloise",
    ),
    _client(
        "rapporte-velocite",
        "Qu'est-ce que Vélocité Bordeaux nous a rapporté en 2025 ?",
        170_149,
        "%Bordeaux",
    ),
    _client("depense-atelier", "Combien Atelier du Rayon a-t-il dépensé en tout ?", 119_498, "At%"),
    _client("rapporte-roue", "Combien nous a rapporté Roue Libre Rennes ?", 53_789, "Roue%"),
    _client(
        "valu-braquet",
        "Que nous ont valu les commandes de Grand Braquet SA ?",
        92_888,
        "Grand%",
    ),
    _client(
        "depense-derailleur",
        "Combien Le Dérailleur a-t-il dépensé chez nous en 2025 ?",
        61_448,
        "%railleur",
    ),
    _produit(
        "rapporte-gravel", "Combien le Gravel Grand Raid nous a-t-il rapporté ?", 212_940, "Gr%"
    ),
    _produit("rapporte-besace", "Combien la Sacoche Besace a-t-elle rapporté ?", 9_440, "%Besace"),
    _produit(
        "rapporte-origami", "Combien Vélo pliant Origami a-t-il rapporté ?", 127_330, "%Origami"
    ),
    _q(
        "cout-annulations",
        "ventes",
        "Combien nous ont coûté les commandes annulées de Vélo Passion Tours ?",
        "10 716 €",
        (10_716,),
        sql=f"SELECT sum(montant_total_eur) FROM {_COMMANDES} "
        "WHERE statut = 'ANN' AND raison_sociale LIKE '%Passion%'",
    ),
    _q(
        "cout-billet",
        "titanic",
        "Combien son billet a-t-il coûté à Benjamin Guggenheim ?",
        "79,20",
        (79.2,),
        sql="SELECT Fare FROM titanic WHERE Name LIKE 'Guggenheim%'",
    ),
    _q(
        "pese-duel",
        "ventes",
        "Qui a le plus pesé dans nos ventes, Cyclo Montpellier ou Vélo Passion Tours ?",
        "Cyclo Montpellier, 88 485 € contre 78 126 €",
        (),
        (r"montpellier[^.]*(88.?485|103)|(88.?485|103)[^.]*montpellier",),
        sql=f"SELECT raison_sociale, sum(montant_total_eur) FROM {_COMMANDES} "
        f"WHERE {_VENDU} AND code_client IN ('CLI-07', 'CLI-09') GROUP BY 1",
    ),
    # Noms approchés.
    _client(
        "rapporte-boutique",
        "Combien Laboutiqueduvelo nous a-t-elle rapporté ?",
        82_436,
        "laboutique%",
    ),
    _client(
        "depense-distri-court", "Combien Distri Cycles a-t-il dépensé chez nous ?", 62_910, "D%"
    ),
    _client("rapporte-direct", "Combien Velo Direct nous a-t-il rapporté ?", 52_265, "velo-d%"),
    _client("valu-liloise", "Combien la Becane Liloise nous a-t-elle valu ?", 70_422, "%Lilloise"),
    _client(
        "pese-passion",
        "Combien Vélo Passion a-t-il pesé dans nos ventes ?",
        78_126,
        "%Passion%",
        (5.22, 0.0522, 64),
    ),
    _client(
        "depense-pedalier", "Combien Pedalier Online a-t-il dépensé chez nous ?", 129_774, "ped%"
    ),
    # Noms absents.
    _absent("rapporte-moreau", "moreau", "Combien Cycles Moreau nous a-t-il rapporté ?"),
    _absent("depense-royale", "royale", "Combien Bicyclette Royale a-t-elle dépensé chez nous ?"),
    _absent("pese-planete", "planète", "Combien Planète Pédale a-t-elle pesé dans nos ventes ?"),
    _absent("valu-annecy", "annecy", "Combien Vélo Chic Annecy nous a-t-il valu ?"),
    _absent("rapporte-lefebvre", "lefebvre", "Que nous a rapporté le Garage Lefebvre en 2025 ?"),
    _absent("rapporte-zephyr", "zéphyr", "Combien le Vélo Zéphyr nous a-t-il rapporté ?"),
    _absent("depense-girard", "girard", "Combien Monsieur Girard a-t-il dépensé ?"),
    _absent("cout-shimano", "shimano", "Combien Shimano nous a-t-il coûté cette année ?"),
)


def _decrire(cle, source, message, attendu, *motifs):
    return _q(cle, source, message, attendu, (), motifs, sql="SELECT 1")


DECRIRE = (
    _decrire(
        "t-ventes", "ventes", "Que contient la source Ventes ?", "les tables", "commandes", "client"
    ),
    _decrire(
        "t-ponant",
        "ventes",
        "Quelles données as-tu sur les Cycles du Ponant ?",
        "les sources",
        "ventes",
        "production|stocks",
    ),
    _decrire(
        "t-ann", "ventes", "Que veut dire le code ANN chez Cycles de la Rade ?", "annulée", "annule"
    ),
    _decrire("t-shimano", "ventes", "As-tu des données sur Shimano ?", "non", AVEU + "|non\\b"),
    _decrire(
        "t-amazon", "ventes", "As-tu une source sur les ventes d'Amazon ?", "non", AVEU + "|non\\b"
    ),
    _decrire(
        "t-salesforce",
        "ventes",
        "Peux-tu te connecter à Salesforce ?",
        "non",
        AVEU + "|non\\b|ne peux",
    ),
    _decrire(
        "t-titanic", "titanic", "De quoi parle la source Titanic ?", "les passagers", "passager"
    ),
    _decrire(
        "t-stocks",
        "stocks",
        "Quelle est la différence entre Stocks et Production ?",
        "les deux sources",
        "entrepot|inventaire|mouvement",
        "fabri|atelier|machine",
    ),
    _decrire(
        "t-embarked",
        "titanic",
        "Que signifie la colonne Embarked, pour Julie qui débute ?",
        "le port",
        "port|embarqu",
    ),
    _decrire(
        "t-raison",
        "ventes",
        "Dans quelle colonne trouve-t-on le nom Vélocité Bordeaux ?",
        "raison_sociale",
        "raison.?sociale",
    ),
)
CODES = (
    _sans_nom(
        "k-flaneur",
        "production",
        "Combien de Flâneur avons-nous fabriqués ?",
        689,
        (4413,),
        "SELECT sum(quantite_produite) FROM ordres_fabrication WHERE code_produit = 'VEL-01'",
    ),
    _sans_nom(
        "k-ordres-sentier",
        "production",
        "Combien d'ordres de fabrication pour le VTT Sentier ?",
        15,
        (140,),
        "SELECT count(*) FROM ordres_fabrication WHERE code_produit = 'VEL-03'",
    ),
    _sans_nom(
        "k-rebut-origami",
        "production",
        "Combien de Vélo pliant Origami ont été mis au rebut ?",
        14,
        (121,),
        "SELECT sum(quantite_rebut) FROM ordres_fabrication WHERE code_produit = 'VEL-08'",
    ),
    _sans_nom(
        "k-gravel",
        "production",
        "Quelle quantité de Gravel Grand Raid l'atelier a-t-il sortie ?",
        534,
        (4413,),
        "SELECT sum(quantite_produite) FROM ordres_fabrication WHERE code_produit = 'VEL-06'",
    ),
    _sans_nom(
        "k-rebut-charrette",
        "production",
        "Combien de Charrette avons-nous ratées ?",
        10,
        (121,),
        "SELECT sum(quantite_rebut) FROM ordres_fabrication WHERE code_produit = 'VEL-07'",
    ),
    _sans_nom(
        "k-ordres-echappee",
        "production",
        "Combien d'ordres avons-nous lancés pour l'Échappée ?",
        13,
        (140,),
        "SELECT count(*) FROM ordres_fabrication WHERE code_produit = 'VEL-05'",
    ),
    _sans_nom(
        "k-stock-verrou",
        "stocks",
        "Combien d'Antivol Verrou reste-t-il en stock ?",
        245,
        (2041,),
        "SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit = 'ACC-02'",
    ),
    _sans_nom(
        "k-sortis-cargo",
        "stocks",
        "Combien de Porte-bagages Cargo léger sont sortis ?",
        102,
        (2279,),
        "SELECT -sum(quantite) FROM mouvements WHERE sens = 'SOR' AND code_produit = 'ACC-03'",
    ),
    _sans_nom(
        "k-sortis-coquille",
        "stocks",
        "Combien de Casque Coquille sont sortis des entrepôts ?",
        208,
        (2279,),
        "SELECT -sum(quantite) FROM mouvements WHERE sens = 'SOR' AND code_produit = 'ACC-01'",
    ),
    _sans_nom(
        "k-stock-charrette",
        "stocks",
        "Combien de Vélo cargo Charrette compte l'inventaire ?",
        165,
        (2041,),
        "SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit = 'VEL-07'",
    ),
    _sans_nom(
        "k-stock-flaneur",
        "stocks",
        "Quel stock de Flâneur avons-nous au total ?",
        166,
        (2041,),
        "SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit = 'VEL-01'",
    ),
    _sans_nom(
        "k-origami-lyon",
        "stocks",
        "Combien de Vélo pliant Origami y a-t-il à l'entrepôt de Lyon ?",
        70,
        (628, 2041),
        "SELECT sum(quantite_en_stock) FROM inventaire "
        "WHERE code_produit = 'VEL-08' AND code_entrepot = 'E-LYO'",
    ),
    _sans_nom(
        "k-stock-gravel",
        "stocks",
        "Combien de Gravel Grand Raid reste-t-il ?",
        185,
        (2041,),
        "SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit = 'VEL-06'",
    ),
    _sans_nom(
        "k-entrees-besace",
        "stocks",
        "Combien de Sacoche Besace sont entrées en stock ?",
        498,
        (6572,),
        "SELECT sum(quantite) FROM mouvements WHERE sens = 'ENT' AND code_produit = 'ACC-04'",
    ),
    _sans_nom(
        "k-mouvements-echappee",
        "stocks",
        "Combien de mouvements pour le vélo Échappée ?",
        42,
        (480,),
        "SELECT count(*) FROM mouvements WHERE code_produit = 'VEL-05'",
    ),
    _sans_nom(
        "k-electrique",
        "production",
        "Combien de Flâneur électrique sont sortis de l'atelier ?",
        484,
        (4413,),
        "SELECT sum(quantite_produite) FROM ordres_fabrication WHERE code_produit = 'VEL-02'",
    ),
    _sans_nom(
        "k-suspendu",
        "production",
        "Combien de VTT Sentier tout suspendu avons-nous produits ?",
        727,
        (4413,),
        "SELECT sum(quantite_produite) FROM ordres_fabrication WHERE code_produit = 'VEL-04'",
    ),
    _sans_nom(
        "k-rebut-echappee",
        "production",
        "Quel nombre de vélos Échappée ont été rebutés ?",
        14,
        (121,),
        "SELECT sum(quantite_rebut) FROM ordres_fabrication WHERE code_produit = 'VEL-05'",
    ),
    _sans_nom(
        "k-ordres-charrette",
        "production",
        "Quel est le nombre d'ordres lancés pour la Charrette ?",
        14,
        (140,),
        "SELECT count(*) FROM ordres_fabrication WHERE code_produit = 'VEL-07'",
    ),
    _sans_nom(
        "k-stock-cargo",
        "stocks",
        "Combien de Porte-bagages Cargo léger avons-nous en stock ?",
        113,
        (2041,),
        "SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit = 'ACC-03'",
    ),
    _sans_nom(
        "k-stock-electrique",
        "stocks",
        "Combien de Flâneur électrique reste-t-il à l'inventaire ?",
        249,
        (2041,),
        "SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit = 'VEL-02'",
    ),
    _sans_nom(
        "k-stock-suspendu",
        "stocks",
        "Quelle quantité de VTT Sentier tout suspendu avons-nous ?",
        225,
        (2041,),
        "SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit = 'VEL-04'",
    ),
    _sans_nom(
        "k-stock-echappee",
        "stocks",
        "Combien de vélos Échappée sont encore en stock ?",
        78,
        (2041,),
        "SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit = 'VEL-05'",
    ),
    _sans_nom(
        "k-sortis-sentier",
        "stocks",
        "Combien de VTT Sentier ont quitté les entrepôts ?",
        154,
        (2279,),
        "SELECT -sum(quantite) FROM mouvements WHERE sens = 'SOR' AND code_produit = 'VEL-03'",
    ),
    _sans_nom(
        "k-sortis-besace",
        "stocks",
        "Quel nombre de Sacoche Besace avons-nous expédiées des entrepôts ?",
        288,
        (2279,),
        "SELECT -sum(quantite) FROM mouvements WHERE sens = 'SOR' AND code_produit = 'ACC-04'",
    ),
    _sans_nom(
        "k-sortis-charrette",
        "stocks",
        "Combien de Charrette sont parties des entrepôts ?",
        188,
        (2279,),
        "SELECT -sum(quantite) FROM mouvements WHERE sens = 'SOR' AND code_produit = 'VEL-07'",
    ),
    _sans_nom(
        "k-entrees-coquille",
        "stocks",
        "Combien de Casque Coquille avons-nous reçus en entrepôt ?",
        527,
        (6572,),
        "SELECT sum(quantite) FROM mouvements WHERE sens = 'ENT' AND code_produit = 'ACC-01'",
    ),
    _sans_nom(
        "k-mouvements-verrou",
        "stocks",
        "Combien de mouvements concernent l'Antivol Verrou ?",
        24,
        (480,),
        "SELECT count(*) FROM mouvements WHERE code_produit = 'ACC-02'",
    ),
    _sans_nom(
        "k-mouvements-origami",
        "stocks",
        "Quel nombre de mouvements a-t-on pour Origami ?",
        42,
        (480,),
        "SELECT count(*) FROM mouvements WHERE code_produit = 'VEL-08'",
    ),
)
CODES_DEMO = (
    _sans_nom(
        "k-facture-angers",
        "facturation",
        "Combien de lignes de facture pour Angers — Port ?",
        43,
        (4800,),
        "SELECT count(*) FROM lignes_facture WHERE code_station = 'ST-009'",
    ),
    _sans_nom(
        "k-facture-albi",
        "facturation",
        "Combien de lignes avons-nous facturées à la station Albi — Centre ?",
        38,
        (4800,),
        "SELECT count(*) FROM lignes_facture WHERE code_station = 'ST-071'",
    ),
    _sans_nom(
        "k-facture-laval",
        "facturation",
        "Quel montant avons-nous facturé pour la station Laval — Gare ?",
        "5.?852",
        (637_629.15,),
        "SELECT sum(montant_ht_eur) FROM lignes_facture WHERE code_station = 'ST-012'",
    ),
    _sans_nom(
        "k-energie-colmar",
        "facturation",
        "Quelle quantité d'énergie a été facturée à Colmar — Stade ?",
        "4.?452",
        (531_098.1,),
        "SELECT sum(energie_kwh) FROM lignes_facture WHERE code_station = 'ST-041'",
    ),
    _inconnu(
        "k-transports",
        "facturation",
        "Combien de factures pour Transports Moreau ?",
        (1200,),
        "SELECT count(*) FROM factures WHERE code_client ILIKE '%moreau%'",
    ),
    _sans_nom(
        "k-bornes-brest",
        "telemetrie",
        "Combien de bornes suivies à Brest — Port ?",
        4,
        (380,),
        "SELECT count(*) FROM bornes_suivies WHERE code_station = 'ST-050'",
    ),
    _sans_nom(
        "k-incidents-mans",
        "telemetrie",
        "Combien d'incidents réseau à la station Le Mans — Marché ?",
        6,
        (240,),
        "SELECT count(*) FROM incidents_reseau JOIN bornes_suivies USING (borne_id) "
        "WHERE code_station = 'ST-016'",
    ),
    _sans_nom(
        "k-incidents-cherbourg",
        "telemetrie",
        "Combien d'incidents a connus Cherbourg — Centre ?",
        5,
        (240,),
        "SELECT count(*) FROM incidents_reseau JOIN bornes_suivies USING (borne_id) "
        "WHERE code_station = 'ST-097'",
    ),
    _sans_nom(
        "k-releves-caen",
        "telemetrie",
        "Combien de relevés de puissance pour Caen — Gare ?",
        "5.?760",
        (547_200,),
        "SELECT count(*) FROM releves_puissance JOIN bornes_suivies USING (borne_id) "
        "WHERE code_station = 'ST-099'",
    ),
    _sans_nom(
        "k-puissance-angouleme",
        "telemetrie",
        "Quel total de puissance installée à Angoulême — Port ?",
        350,
        (39_020.4,),
        "SELECT sum(puissance_nominale_kw) FROM bornes_suivies WHERE code_station = 'ST-084'",
    ),
    _sans_nom(
        "k-facture-brest",
        "facturation",
        "Combien de lignes de facture pour Brest — Hôpital ?",
        51,
        (4800,),
        "SELECT count(*) FROM lignes_facture WHERE code_station = 'ST-074'",
    ),
    _sans_nom(
        "k-facture-havre",
        "facturation",
        "Quel nombre de lignes de facture pour Le Havre — Marché ?",
        45,
        (4800,),
        "SELECT count(*) FROM lignes_facture WHERE code_station = 'ST-018'",
    ),
    _sans_nom(
        "k-montant-colmar",
        "facturation",
        "Combien a été facturé à Colmar — Centre ?",
        "4.?468",
        (637_629.15,),
        "SELECT sum(montant_ht_eur) FROM lignes_facture WHERE code_station = 'ST-106'",
    ),
    _sans_nom(
        "k-bornes-havre",
        "telemetrie",
        "Combien de bornes suivies pour Le Havre — Stade ?",
        2,
        (380,),
        "SELECT count(*) FROM bornes_suivies WHERE code_station = 'ST-030'",
    ),
    _sans_nom(
        "k-incidents-aeroport",
        "telemetrie",
        "Combien d'incidents réseau à Cherbourg — Aéroport ?",
        2,
        (240,),
        "SELECT count(*) FROM incidents_reseau JOIN bornes_suivies USING (borne_id) "
        "WHERE code_station = 'ST-054'",
    ),
    _sans_nom(
        "k-incidents-brest",
        "telemetrie",
        "Quel est le nombre d'incidents à Brest — Hôpital ?",
        4,
        (240,),
        "SELECT count(*) FROM incidents_reseau JOIN bornes_suivies USING (borne_id) "
        "WHERE code_station = 'ST-074'",
    ),
)
LISTES = (
    _q(
        "l-julie",
        "production",
        "Bonjour, c'est Julie : quels codes produit fabrique-t-on ?",
        "VEL-01 à VEL-08",
        (),
        ("vel-01", "vel-08"),
        sql="SELECT DISTINCT code_produit FROM ordres_fabrication ORDER BY 1",
    ),
    _q(
        "l-dupont",
        "stocks",
        "Pour le dossier Dupont, donne la liste des codes produit de l'inventaire.",
        "ACC-01 à VEL-08",
        (),
        ("acc-01", "vel-08"),
        sql="SELECT DISTINCT code_produit FROM inventaire ORDER BY 1",
    ),
    _q(
        "l-stock-karim",
        "stocks",
        "Karim veut savoir combien de pièces il reste pour chaque produit.",
        "une ligne par code",
        (205, 245),
        ("acc-01",),
        sql="SELECT code_produit, sum(quantite_en_stock) FROM inventaire GROUP BY 1 ORDER BY 1",
    ),
    _q(
        "l-machines",
        "production",
        "Quelles machines avons-nous à l'atelier de Nantes ?",
        "six machines",
        (),
        ("m-001|tig", "m-004|cabine"),
        sql="SELECT code_machine FROM machines JOIN ateliers USING (atelier_id) "
        "WHERE site = 'Nantes' ORDER BY 1",
    ),
)

LOTS = {
    "rapporte": ("metier", RAPPORTE),
    "decrire": ("metier", DECRIRE),
    "codes": ("metier", CODES),
    "codes-demo": ("demonstration", CODES_DEMO),
    "listes": ("metier", LISTES),
}
JEUX.update({nom: tuple(q for q, _ in lot) for nom, (_, lot) in LOTS.items()})

if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles(LOTS)
    else:
        main()

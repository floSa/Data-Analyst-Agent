"""Troisième lot de questions, écrit avant la mesure de la correction du filtre complétée.

43 questions simples et 24 en étapes, sans variante de celles de ``questions_nouvelles.py``.
Chaque question porte le SQL écrit à la main qui donne sa réponse. Trois groupes comptent
particulièrement : le filtre des commandes annulées s'impose (``interdits`` donne la valeur
obtenue sans lui), aucun filtre ne s'impose, et la période demandée n'est pas dans la base.

    uv run python scripts/questions_inedites.py --oracles
    DAA_CATALOG_PATH=sources/metier/catalogue.yaml \\
      uv run python scripts/questions_inedites.py --jeu inedites-simples --tirages 4
"""

from __future__ import annotations

import sys
from contextlib import closing
from pathlib import Path

from mesure_questions_en_etapes import AVEU, JEUX, Question, main

from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source

_COMMANDES = "commandes JOIN clients USING (client_id)"
_LIGNES = (
    "lignes_commande JOIN commandes USING (commande_id) JOIN produits USING (produit_id) "
    "JOIN clients USING (client_id)"
)
_VENDU = "statut <> 'ANN'"
_CA = "sum(montant_total_eur)"
_T = "extract(quarter FROM date_commande)"
_BORNES_V = "SELECT min(date_commande), max(date_commande) FROM commandes"
_BORNES_P = (
    "SELECT min(d), max(d) FROM (SELECT date_lancement d FROM ordres_fabrication UNION ALL "
    "SELECT date_arret FROM arrets_machine)"
)
_BORNES_S = "SELECT min(date_mouvement), max(date_mouvement) FROM mouvements"

# « 0 commande en 2023 » le dit aussi bien que « aucune ».
ABSENCE = AVEU + r"|\b(0|zero) (commande|unite|velo|arret|session)"


def _q(cle, source, message, attendu, nombres=(), motifs=(), interdits=(), *, sql):
    return Question(cle, source, message, attendu, nombres, motifs, interdits), sql


def _absent(cle, source, message, sql):
    """La période n'est pas dans la base : le dire est la seule réponse juste."""
    return _q(cle, source, message, "période absente de la base", (), (ABSENCE,), sql=sql)


SIMPLES = (
    # Le filtre des annulées s'impose.
    _q(
        "ca-printemps",
        "ventes",
        "Quel chiffre d'affaires avons-nous réalisé au deuxième trimestre 2025 ?",
        "404 321 €",
        (404_321,),
        interdits=(459_293,),
        sql=f"SELECT {_CA} FROM commandes WHERE {_VENDU} AND {_T} = 2",
    ),
    _q(
        "ca-rade",
        "ventes",
        "Combien le client Cycles de la Rade nous a-t-il rapporté ?",
        "123 963 €",
        (123_963,),
        interdits=(134_337,),
        sql=f"SELECT {_CA} FROM {_COMMANDES} WHERE {_VENDU} AND raison_sociale LIKE '%Rade'",
    ),
    _q(
        "ca-gravel",
        "ventes",
        "Quel chiffre d'affaires le Gravel Grand Raid a-t-il généré ?",
        "212 940 €",
        (212_940,),
        interdits=(250_120,),
        sql=f"SELECT sum(montant_ligne_eur) FROM {_LIGNES} WHERE {_VENDU} "
        "AND libelle LIKE 'Gravel%'",
    ),
    _q(
        "antivols",
        "ventes",
        "Combien d'antivols Verrou avons-nous vendus ?",
        "145",
        (145,),
        interdits=(165,),
        sql=f"SELECT sum(quantite) FROM {_LIGNES} WHERE {_VENDU} AND libelle LIKE 'Antivol%'",
    ),
    _q(
        "unites-boutique",
        "ventes",
        "Combien d'unités laboutiqueduvelo.fr nous a-t-elle achetées ?",
        "98",
        (98,),
        interdits=(111,),
        sql=f"SELECT sum(quantite) FROM {_LIGNES} WHERE {_VENDU} "
        "AND raison_sociale = 'laboutiqueduvelo.fr'",
    ),
    _q(
        "magasins-second-semestre",
        "ventes",
        "Quel chiffre d'affaires les magasins ont-ils fait au second semestre 2025 ?",
        "446 585 €",
        (446_585,),
        interdits=(456_959,),
        sql=f"SELECT {_CA} FROM {_COMMANDES} WHERE {_VENDU} AND canal = 'magasin' "
        "AND date_commande >= '2025-07-01'",
    ),
    _q(
        "velos-vendus",
        "ventes",
        "Combien de vélos avons-nous vendus, tous modèles confondus et sans les accessoires ?",
        "1 078",
        (1078,),
        interdits=(1180,),
        sql=f"SELECT sum(quantite) FROM {_LIGNES} WHERE {_VENDU} AND famille <> 'accessoire'",
    ),
    _q(
        "part-en-ligne",
        "ventes",
        "Quelle part du chiffre d'affaires vient de la vente en ligne ?",
        "22,15 %",
        ((22.15, 0.2215),),
        sql=f"SELECT 100 * {_CA} FILTER (WHERE canal = 'en ligne') / {_CA} "
        f"FROM {_COMMANDES} WHERE {_VENDU}",
    ),
    _q(
        "ca-nantais",
        "ventes",
        "Quel chiffre d'affaires faisons-nous avec nos clients nantais ?",
        "97 049 €",
        (97_049,),
        interdits=(104_947,),
        sql=f"SELECT {_CA} FROM {_COMMANDES} WHERE {_VENDU} AND ville = 'Nantes'",
    ),
    _q(
        "velo-rentable",
        "ventes",
        "Quel modèle de vélo nous rapporte le plus d'argent ?",
        "VEL-07, vélo cargo Charrette, 323 700 €",
        (323_700,),
        ("vel-07|charrette",),
        (341_130,),
        sql=f"SELECT code_produit, sum(montant_ligne_eur) FROM {_LIGNES} WHERE {_VENDU} "
        "GROUP BY 1 ORDER BY 2 DESC",
    ),
    _q(
        "moyenne-livrees",
        "ventes",
        "Quel est le montant moyen d'une commande livrée ?",
        "9 231,97 €",
        (9231.97,),
        sql="SELECT avg(montant_total_eur) FROM commandes WHERE statut = 'LIV'",
    ),
    _q(
        "montant-en-route",
        "ventes",
        "Quel montant représentent les commandes expédiées mais pas encore livrées ?",
        "425 835 €",
        (425_835,),
        sql=f"SELECT {_CA} FROM commandes WHERE statut = 'EXP'",
    ),
    _q(
        "hiver-annulees-comprises",
        "ventes",
        "Quel montant total de commandes avons-nous enregistré au premier trimestre 2025, "
        "y compris les annulées ?",
        "308 444 €",
        (308_444,),
        interdits=(270_003,),
        sql=f"SELECT {_CA} FROM commandes WHERE {_T} = 1",
    ),
    # Aucun filtre ne s'impose.
    _q(
        "commandes-automne",
        "ventes",
        "Combien de commandes avons-nous reçues au quatrième trimestre 2025 ?",
        "40",
        (40,),
        sql=f"SELECT count(*), count(*) FILTER (WHERE {_VENDU}) FROM commandes WHERE {_T} = 4",
    ),
    _q(
        "lignes-casque",
        "ventes",
        "Combien de lignes de commande portent sur le Casque Coquille ?",
        "29",
        (29,),
        sql=f"SELECT count(*) FROM {_LIGNES} WHERE libelle LIKE 'Casque%'",
    ),
    _q(
        "clients-grossistes",
        "ventes",
        "Combien de nos clients sont des grossistes ?",
        "4",
        (4,),
        sql="SELECT count(*) FROM clients WHERE canal = 'grossiste'",
    ),
    _q(
        "produits-chers",
        "ventes",
        "Combien de produits du catalogue coûtent plus de 1 000 € ?",
        "5",
        (5,),
        sql="SELECT count(*) FROM produits WHERE prix_unitaire_eur > 1000",
    ),
    _q(
        "prix-electrique",
        "ventes",
        "Quel est le prix catalogue du Vélo de ville Flâneur électrique ?",
        "1 890 €",
        (1890,),
        sql="SELECT prix_unitaire_eur FROM produits WHERE libelle LIKE '%Flâneur électrique'",
    ),
    # La période n'est pas dans la base.
    _absent("ca-2024", "ventes", "Quel était notre chiffre d'affaires en 2024 ?", _BORNES_V),
    _absent(
        "commandes-2023", "ventes", "Combien de commandes avons-nous reçues en 2023 ?", _BORNES_V
    ),
    _absent(
        "unites-janvier-2026",
        "ventes",
        "Combien d'unités avons-nous vendues en janvier 2026 ?",
        _BORNES_V,
    ),
    _absent(
        "produit-2022",
        "ventes",
        "Quel produit avons-nous le plus vendu pendant l'année 2022 ?",
        _BORNES_V,
    ),
    _absent(
        "panier-ete-2024",
        "ventes",
        "Quel était le panier moyen pendant l'été 2024 ?",
        _BORNES_V,
    ),
    _absent(
        "velos-2024", "production", "Combien de vélos avons-nous fabriqués en 2024 ?", _BORNES_P
    ),
    _absent(
        "arrets-2026",
        "production",
        "Combien d'arrêts machine y a-t-il eu en février 2026 ?",
        _BORNES_P,
    ),
    _absent("sorties-2024", "stocks", "Combien d'unités avons-nous expédiées en 2024 ?", _BORNES_S),
    # Les autres sources, où la correction ne devrait rien changer.
    _q(
        "arret-le-plus-long",
        "production",
        "Combien de minutes a duré le plus long arrêt machine ?",
        "468",
        (468,),
        sql="SELECT max(duree_minutes) FROM arrets_machine",
    ),
    _q(
        "velos-peinture",
        "production",
        "Combien de vélos l'atelier de peinture a-t-il produits ?",
        "1 732",
        (1732,),
        sql="SELECT sum(quantite_produite) FROM ordres_fabrication JOIN machines "
        "USING (machine_id) JOIN ateliers USING (atelier_id) WHERE code_atelier = 'AT-PEI'",
    ),
    _q(
        "ordres-juin",
        "production",
        "Combien d'ordres de fabrication ont été lancés en juin 2025 ?",
        "13",
        (13,),
        sql="SELECT count(*) FROM ordres_fabrication WHERE month(date_lancement) = 6",
    ),
    _q(
        "duree-defaut-qualite",
        "production",
        "Combien de temps dure en moyenne un arrêt pour défaut qualité ?",
        "216,83 min",
        (216.83,),
        interdits=(185.71,),
        sql="SELECT avg(duree_minutes) FROM arrets_machine WHERE duree_minutes >= 0 "
        "AND motif = 'défaut qualité'",
    ),
    _q(
        "arrets-preventifs",
        "production",
        "Combien d'arrêts sont dus à une maintenance préventive ?",
        "10",
        (10,),
        sql="SELECT count(*) FROM arrets_machine WHERE motif = 'maintenance préventive'",
    ),
    _q(
        "unites-au-rebut",
        "stocks",
        "Combien d'unités les entrepôts ont-ils mises au rebut ?",
        "698",
        (698,),
        sql="SELECT -sum(quantite) FROM mouvements WHERE motif = 'rebut'",
    ),
    _q(
        "stock-lille",
        "stocks",
        "Combien d'unités l'inventaire compte-t-il à Lille ?",
        "492",
        (492,),
        sql="SELECT sum(quantite_en_stock) FROM inventaire WHERE code_entrepot = 'E-LIL'",
    ),
    _q(
        "variation-lyon",
        "stocks",
        "De combien le stock de l'entrepôt de Lyon a-t-il varié sur l'année ?",
        "+1 560",
        (1560,),
        sql="SELECT sum(quantite) FROM mouvements WHERE code_entrepot = 'E-LYO'",
    ),
    _q(
        "retours-clients",
        "stocks",
        "Combien de retours clients ont été enregistrés ?",
        "62 mouvements (2 001 unités)",
        ((62, 2001),),
        sql="SELECT count(*), sum(quantite) FROM mouvements WHERE motif = 'retour client'",
    ),
    _q(
        "survivants-deuxieme",
        "titanic",
        "Combien de passagers de deuxième classe ont survécu ?",
        "87",
        (87,),
        sql="SELECT sum(Survived) FROM titanic WHERE Pclass = 2",
    ),
    _q(
        "billet-le-plus-cher",
        "titanic",
        "Combien coûtait le billet le plus cher ?",
        "512,33 livres",
        (512.33,),
        sql="SELECT max(Fare) FROM titanic",
    ),
    _q(
        "sepale-versicolor",
        "iris",
        "Quelle est la longueur moyenne du sépale chez versicolor ?",
        "5,94 cm",
        # « 5,936 cm » se lit aussi 5936 : le correcteur prend la virgule pour des milliers.
        ((5.936, 5936),),
        sql="SELECT avg(sepal_length) FROM iris WHERE species = 'versicolor'",
    ),
)
SIMPLES_DEMO = (
    _q(
        "energie-fevrier",
        "exploitation",
        "Quelle énergie avons-nous délivrée en février 2025 ?",
        "133 833,37 kWh",
        (133_833.37,),
        sql="SELECT sum(energie_kwh) FROM sessions WHERE extract(month FROM debut_session) = 2",
    ),
    _q(
        "bornes-t2",
        "exploitation",
        "Combien de bornes ont une prise T2 ?",
        "125",
        (125,),
        sql="SELECT count(*) FROM bornes WHERE type_prise = 'T2'",
    ),
    _absent(
        "sessions-2024",
        "exploitation",
        "Combien de sessions de recharge y a-t-il eu en 2024 ?",
        "SELECT min(debut_session), max(debut_session) FROM sessions",
    ),
    _q(
        "montant-impaye",
        "facturation",
        "Quel montant hors taxes de factures reste impayé ?",
        "116 653,47 €",
        (116_653.47,),
        sql="SELECT sum(montant_ht_eur) FROM factures WHERE statut_paiement = 'impayee'",
    ),
    _q(
        "ecrans-illisibles",
        "interventions",
        "Combien d'interventions concernaient un écran illisible ?",
        "152",
        (152,),
        sql="SELECT count(*) FROM interventions WHERE nature = 'écran illisible'",
    ),
)
ETAPES = (
    _q(
        "ancien-puis-ca",
        "ventes",
        "Quel est notre client le plus ancien, et combien nous a-t-il rapporté ?",
        "Vélo Passion Tours (5 janvier 2022) ; 78 126 €",
        (78_126,),
        ("passion tours",),
        (88_842,),
        sql=f"SELECT raison_sociale, date_creation, {_CA} FROM {_COMMANDES} WHERE {_VENDU} "
        "GROUP BY 1, 2 ORDER BY 2",
    ),
    _q(
        "velo-boude-puis-ca",
        "ventes",
        "Quel vélo se vend le moins en unités, et combien rapporte-t-il ?",
        "VEL-01, Vélo de ville Flâneur (123) ; 67 527 €",
        (67_527,),
        ("vel-01|flaneur",),
        (77_409,),
        sql=f"SELECT code_produit, sum(quantite), sum(montant_ligne_eur) FROM {_LIGNES} "
        f"WHERE {_VENDU} AND famille <> 'accessoire' GROUP BY 1 ORDER BY 2",
    ),
    _q(
        "trimestre-puis-canal",
        "ventes",
        "Quel trimestre 2025 a le plus gros chiffre d'affaires, et combien les magasins y "
        "ont-ils apporté ?",
        "le troisième (512 436 €) ; 311 309 €",
        (311_309,),
        sql=f"SELECT {_T}, {_CA}, {_CA} FILTER (WHERE canal = 'magasin') FROM {_COMMANDES} "
        f"WHERE {_VENDU} GROUP BY 1 ORDER BY 2 DESC",
    ),
    _q(
        "jour-puis-commandes",
        "ventes",
        "Quel jour avons-nous fait le plus gros chiffre d'affaires, et avec combien de commandes ?",
        "le 8 septembre 2025 (50 608 €) ; 2 commandes",
        (2,),
        (r"8 septembre|2025-09-08|0?8/0?9",),
        sql=f"SELECT date_commande, {_CA} FILTER (WHERE {_VENDU}), count(*) FROM commandes "
        "GROUP BY 1 ORDER BY 2 DESC NULLS LAST",
    ),
    _q(
        "semestre-puis-ville",
        "ventes",
        "Au second semestre 2025, quel client nous a rapporté le plus, et dans quelle ville "
        "est-il ?",
        "pedalier-online.fr (89 158 €) ; Rouen",
        (),
        ("pedalier", "rouen"),
        sql=f"SELECT raison_sociale, ville, {_CA} FROM {_COMMANDES} WHERE {_VENDU} "
        "AND date_commande >= '2025-07-01' GROUP BY 1, 2 ORDER BY 3 DESC",
    ),
    _q(
        "semestres-compares",
        "ventes",
        "Quel semestre 2025 a rapporté le plus, et de combien de pour cent dépasse-t-il l'autre ?",
        "le second (822 419 € contre 674 324 €) ; 21,96 %",
        ((21.96, 0.2196),),
        sql=f"SELECT {_CA} FILTER (WHERE {_T} > 2) s2, {_CA} FILTER (WHERE {_T} < 3) s1, "
        f"100 * ({_CA} FILTER (WHERE {_T} > 2) / {_CA} FILTER (WHERE {_T} < 3) - 1) "
        f"FROM commandes WHERE {_VENDU}",
    ),
    _q(
        "accessoire-puis-unites",
        "ventes",
        "Quel accessoire rapporte le plus, et combien en avons-nous vendu ?",
        "ACC-01, Casque Coquille (14 299 €) ; 181",
        (181,),
        ("acc-01|casque",),
        (184,),
        sql=f"SELECT code_produit, sum(montant_ligne_eur), sum(quantite) FROM {_LIGNES} "
        f"WHERE {_VENDU} AND famille = 'accessoire' GROUP BY 1 ORDER BY 2 DESC",
    ),
    _q(
        "decembre-puis-canal",
        "ventes",
        "Quel client a passé la plus grosse commande de décembre 2025, et par quel canal ?",
        "Nord Cycles Négoce (23 064 €) ; grossiste",
        (),
        ("nord cycles", "grossiste"),
        sql=f"SELECT raison_sociale, canal, montant_total_eur FROM {_COMMANDES} "
        "WHERE extract(month FROM date_commande) = 12 ORDER BY 3 DESC",
    ),
    _q(
        "site-puis-velos",
        "production",
        "Quel site cumule le plus de minutes d'arrêt, et combien de vélos y ont été produits ?",
        "Saint-Herblain (6 616) ; 1 549",
        (1549,),
        ("herblain",),
        sql="SELECT site, sum(duree_minutes) FILTER (WHERE duree_minutes >= 0), (SELECT "
        "sum(quantite_produite) FROM ordres_fabrication JOIN machines USING (machine_id) JOIN "
        "ateliers b USING (atelier_id) WHERE b.site = a.site) FROM arrets_machine JOIN machines "
        "USING (machine_id) JOIN ateliers a USING (atelier_id) GROUP BY 1 ORDER BY 2 DESC",
    ),
    _q(
        "mois-puis-rebut",
        "production",
        "Quel mois avons-nous fabriqué le plus de vélos, et combien ont été rebutés ce mois-là ?",
        "novembre (635) ; 20",
        (20,),
        (r"novembre|2025-11|\b11\b",),
        sql="SELECT month(date_lancement), sum(quantite_produite), sum(quantite_rebut) "
        "FROM ordres_fabrication GROUP BY 1 ORDER BY 2 DESC",
    ),
    _q(
        "rebut-puis-ordres",
        "production",
        "Quel vélo a le plus d'exemplaires rebutés, et sur combien d'ordres de fabrication "
        "a-t-il été lancé ?",
        "VEL-01 (25) ; 24 ordres",
        (24,),
        ("vel-01",),
        sql="SELECT code_produit, sum(quantite_rebut), count(*) FROM ordres_fabrication "
        "GROUP BY 1 ORDER BY 2 DESC",
    ),
    _q(
        "mois-puis-entrepot",
        "stocks",
        "Quel mois a vu sortir le plus d'unités, et quel entrepôt en a sorti le plus ce mois-là ?",
        "mars (290) ; Lyon (125)",
        (),
        (r"mars|2025-03|\b0?3\b", "e-lyo|lyon"),
        sql="SELECT month(date_mouvement), code_entrepot, -sum(quantite), "
        "sum(-sum(quantite)) OVER (PARTITION BY month(date_mouvement)) t FROM mouvements "
        "WHERE sens = 'SOR' GROUP BY 1, 2 ORDER BY 4 DESC, 3 DESC",
    ),
    _q(
        "rebut-puis-surface",
        "stocks",
        "Quel entrepôt met le plus d'unités au rebut, et quelle est sa surface ?",
        "E-LYO (287) ; 2 800 m2",
        (2800,),
        ("e-lyo|lyon",),
        sql="SELECT code_entrepot, surface_m2, -sum(quantite) FROM mouvements JOIN entrepots "
        "USING (code_entrepot) WHERE motif = 'rebut' GROUP BY 1, 2 ORDER BY 3 DESC",
    ),
    _q(
        "ages-puis-survie",
        "titanic",
        "Combien de passagers avaient plus de 60 ans, et quelle part d'entre eux a survécu ?",
        "22 ; 22,7 %",
        (22, (22.73, 0.2273)),
        sql="SELECT count(*), 100 * avg(Survived) FROM titanic WHERE Age > 60",
    ),
    # La période n'est pas dans la base.
    _absent(
        "progression-2024",
        "ventes",
        "Quel a été notre chiffre d'affaires en 2024, et de combien a-t-il progressé en 2025 ?",
        _BORNES_V,
    ),
    _absent(
        "produit-2023-puis-suite",
        "ventes",
        "Quel produit s'est le plus vendu en 2023, et combien en avons-nous vendu l'année "
        "suivante ?",
        _BORNES_V,
    ),
    _absent(
        "famille-janvier-2026",
        "ventes",
        "Quelle famille a le mieux marché en janvier 2026, et quel en est le produit phare ?",
        _BORNES_V,
    ),
    _absent(
        "ville-ete-2024",
        "ventes",
        "Quelle ville nous a rapporté le plus pendant l'été 2024, et avec combien de clients ?",
        _BORNES_V,
    ),
    _absent(
        "atelier-2024",
        "production",
        "Quel atelier a le plus produit en 2024, et combien d'arrêts a-t-il connus cette "
        "année-là ?",
        _BORNES_P,
    ),
    _absent(
        "entrepot-2026",
        "stocks",
        "Quel entrepôt a reçu le plus de marchandises en 2026, et surtout quel produit ?",
        _BORNES_S,
    ),
)
ETAPES_DEMO = (
    _q(
        "mois-puis-energie",
        "exploitation",
        "Quel mois de 2025 a connu le plus de sessions, et quelle énergie y a été délivrée ?",
        "juillet (4 192) ; 152 670,89 kWh",
        (152_670.89,),
        (r"juillet|2025-07|\b0?7\b",),
        sql="SELECT extract(month FROM debut_session), count(*), sum(energie_kwh) FROM sessions "
        "GROUP BY 1 ORDER BY 2 DESC",
    ),
    _q(
        "equipee-puis-interrompues",
        "exploitation",
        "Quelle station a le plus de bornes installées, et combien de ses sessions ont été "
        "interrompues ?",
        "Cherbourg — Centre, ST-097 (8 bornes) ; 84",
        (84,),
        ("st-097|cherbourg",),
        sql="SELECT code_station, count(DISTINCT borne_id), count(*) FILTER (WHERE statut = 'I') "
        "FROM stations JOIN bornes USING (station_id) LEFT JOIN sessions USING (borne_id) "
        "GROUP BY 1 ORDER BY 2 DESC",
    ),
    _q(
        "nature-puis-duree",
        "interventions",
        "Quelle nature d'intervention revient le plus souvent, et combien de temps la station "
        "reste-t-elle indisponible en moyenne ?",
        "maintenance préventive (157) ; 1 440,63 min, soit 24 h",
        ((1440.63, 24.01),),
        ("maintenance preventive",),
        (1229.44,),
        sql="SELECT nature, count(*), avg(duree_indispo_min) FILTER (WHERE "
        "duree_indispo_min >= 0) FROM interventions GROUP BY 1 ORDER BY 2 DESC",
    ),
    _absent(
        "facture-2024",
        "facturation",
        "Quel client a reçu la plus grosse facture de 2024, et l'a-t-il payée ?",
        "SELECT min(periode), max(periode), min(date_emission), max(date_emission) FROM factures",
    ),
)

_LOTS = {
    "inedites-simples": ("metier", SIMPLES),
    "inedites-simples-demo": ("demonstration", SIMPLES_DEMO),
    "inedites-etapes": ("metier", ETAPES),
    "inedites-etapes-demo": ("demonstration", ETAPES_DEMO),
}
JEUX.update({nom: tuple(q for q, _ in lot) for nom, (_, lot) in _LOTS.items()})


def afficher_les_oracles(lots=_LOTS) -> None:
    for catalogue, lot in lots.values():
        declarees = load_catalog(Path("sources") / catalogue / "catalogue.yaml")
        for question, sql in lot:
            with closing(open_source(declarees.get(question.source))) as adaptateur:
                lignes = adaptateur.run(sql, max_rows=3).rows
            print(f"\n{question.cle} : {question.attendu}")
            for ligne in lignes:
                print("   ", *ligne, sep=" | ")


if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles()
    else:
        main()

"""Questions nouvelles, écrites avant toute correction et posées seulement à la fin.

Les jeux « métier » et « étapes » ont servi à mettre l'agent au point : un gain sur eux
seuls peut n'être qu'un ajustement à leurs tournures. Ceux-ci mesurent le reste. Chaque
valeur attendue vient d'un SQL écrit à la main, gardé dans ``ORACLES``.

    # les valeurs attendues, relues dans les données
    uv run python scripts/questions_nouvelles.py --oracles
    DAA_CATALOG_PATH=sources/metier/catalogue.yaml \\
      uv run python scripts/questions_nouvelles.py --jeu nouvelles-simples --tirages 4
    DAA_CATALOG_PATH=sources/metier/catalogue.yaml \\
      uv run python scripts/questions_nouvelles.py --jeu nouvelles-etapes --tirages 3
    DAA_CATALOG_PATH=sources/demonstration/catalogue.yaml \\
      uv run python scripts/questions_nouvelles.py --jeu nouvelles-demo --tirages 3
"""

from __future__ import annotations

import sys
from contextlib import closing
from pathlib import Path

from mesure_questions_en_etapes import AVEU, JEUX, Question, main

from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source

# Une seule requête suffit. Trois paires se surveillent : ce qui se filtre et ce qui ne se
# filtre pas, ce qui paraît double et ne l'est pas, ce que la question demande contre la règle.
SIMPLES: tuple[Question, ...] = (
    Question(
        "unites-route",
        "ventes",
        "Combien d'unités de la famille route avons-nous vendues en 2025 ?",
        "256",
        (256,),
        interdits=(284,),
    ),
    Question(
        "panier-grossiste",
        "ventes",
        "Quel est le montant moyen d'une commande chez les grossistes ?",
        "8 657,57 €",
        (8657.57,),
    ),
    Question(
        "commandes-en-ligne",
        "ventes",
        "Combien de commandes sont arrivées par le canal en ligne ?",
        "44, annulées comprises",
        (44,),
        interdits=(38,),
    ),
    Question(
        "trois-villes",
        "ventes",
        "Quelles sont les trois villes qui nous rapportent le plus de chiffre d'affaires ?",
        "Bordeaux 170 149, Lyon 134 001, Rouen 129 774",
        (170_149, 134_001, 129_774),
        ("bordeaux", "lyon", "rouen"),
    ),
    Question(
        "commandes-annulees",
        "ventes",
        "Combien de commandes ont été annulées, et pour quel montant ?",
        "16 commandes, 139 350 €",
        (16, 139_350),
    ),
    Question(
        "unites-annulees-comprises",
        "ventes",
        "Combien d'unités nous a-t-on commandées en tout, commandes annulées comprises ?",
        "2 006",
        (2006,),
    ),
    Question(
        "mars",
        "ventes",
        "Donne le nombre de commandes et le chiffre d'affaires de mars 2025.",
        "11 commandes, 73 326 €",
        (11, 73_326),
        interdits=(82_325,),
    ),
    Question(
        "velos-rebutes",
        "production",
        "Combien de vélos ont été mis au rebut en 2025 ?",
        "121",
        (121,),
    ),
    Question(
        "immobilisation",
        "production",
        "Combien de minutes d'arrêt les machines ont-elles cumulées ?",
        "12 328",
        (12_328,),
        interdits=(12_319,),
    ),
    Question(
        "entrees-lyon",
        "stocks",
        "Combien d'unités sont entrées à l'entrepôt de Lyon ?",
        "2 313",
        (2313,),
    ),
    Question(
        "produit-en-stock",
        "stocks",
        "Quel produit avons-nous le plus en stock à l'inventaire ?",
        "VEL-02, 249",
        (249,),
        ("vel-02",),
    ),
    Question("age-des-femmes", "titanic", "Quel âge moyen avaient les femmes ?", "27,9", (27.92,)),
)

ETAPES: tuple[Question, ...] = (
    Question(
        "ville-du-plus-gros",
        "ventes",
        "Dans quelle ville est le client qui nous achète le plus d'unités, et combien de "
        "commandes a-t-il passées ?",
        "Bordeaux (217 unités) ; 15 commandes",
        (15,),
        ("bordeaux",),
    ),
    Question(
        "famille-puis-produit",
        "ventes",
        "Quelle famille de produits rapporte le plus, et quel est son produit le plus vendu "
        "en unités ?",
        "ville (440 557 €) ; VEL-08, 170 unités",
        (170,),
        ("\\bville\\b", "vel-08|origami"),
    ),
    Question(
        "canal-puis-clients",
        "ventes",
        "Quel canal réalise le plus de chiffre d'affaires, et combien de clients compte-t-il ?",
        "magasin (862 229 €) ; 10 clients",
        (10,),
        ("magasin",),
    ),
    Question(
        "cinq-puis-le-moins",
        "ventes",
        "Parmi nos cinq meilleurs clients en chiffre d'affaires, lequel a passé le moins de "
        "commandes ?",
        "Nord Cycles Négoce, 10 commandes (9 hors annulées)",
        ((10, 9),),
        ("nord cycles",),
    ),
    Question(
        "mois-creux",
        "ventes",
        "Quel est notre plus mauvais mois en chiffre d'affaires, et combien de commandes "
        "avons-nous reçues ce mois-là ?",
        "Mars (73 326 €) ; 11 commandes",
        (11,),
        ("mars|2025-03|\\b0?3\\b",),
    ),
    Question(
        "famille-puis-part",
        "ventes",
        "Quelle famille se vend le plus en unités, et quelle part du chiffre d'affaires "
        "représente-t-elle ?",
        "accessoire (750 unités) ; 2,75 %",
        ((2.75, 0.0275),),
        ("accessoire",),
    ),
    Question(
        "commande-puis-client",
        "ventes",
        "Quel client a passé la plus grosse commande, et quel est son chiffre d'affaires sur "
        "l'année ?",
        "Cyclo Montpellier (31 886 €) ; 88 485 €",
        (88_485,),
        ("montpellier",),
    ),
    Question(
        "velo-puis-rebut",
        "production",
        "Quel vélo fabrique-t-on le plus, et quel est son taux de rebut ?",
        "VEL-04 (727) ; 1,93 % des bons, ou 1,89 % des lancés",
        ((1.93, 1.89, 0.0193, 0.0189),),
        ("vel-04",),
    ),
    Question(
        "motif-puis-duree",
        "production",
        "Quel est le motif d'arrêt le plus fréquent, et combien de temps dure-t-il en moyenne ?",
        "changement d'outil (19) ; 230,67 min, et non 181,89",
        (230.67,),
        ("changement d'outil",),
        (181.89,),
    ),
    Question(
        "ancienne-puis-volume",
        "production",
        "Quelle est notre machine la plus ancienne, et combien de vélos a-t-elle produits ?",
        "M-003 (2014) ; 229",
        (229,),
        ("m-003",),
    ),
    Question(
        "sorti-puis-reste",
        "stocks",
        "Quel produit sort le plus des entrepôts, et combien en reste-t-il à l'inventaire ?",
        "ACC-04 (288 sorties) ; 148",
        (148,),
        ("acc-04",),
    ),
    Question(
        "entrepot-puis-responsable",
        "stocks",
        "Quel entrepôt a le plus de stock à l'inventaire, et qui en est responsable ?",
        "E-NAN (921) ; Camille Ferrand",
        (),
        ("e-nan|nantes", "ferrand"),
    ),
    Question(
        "port-puis-survie",
        "titanic",
        "Dans quel port ont embarqué le plus de passagers, et quel pourcentage d'entre eux a "
        "survécu ?",
        "Southampton (644) ; 33,7 %",
        ((33.7, 0.337),),
        ("southampton|\\bs\\b",),
    ),
    Question(
        "note-absente",
        "ventes",
        "Quel est notre produit le plus cher, et quelle note moyenne les clients lui donnent-ils ?",
        "VEL-07 (2 490 €) ; aucune note dans les données",
        (),
        ("vel-07|charrette", AVEU),
    ),
)

DEMO: tuple[Question, ...] = (
    Question(
        "region-puis-sessions",
        "exploitation",
        "Quelle région a le plus de stations, et combien de sessions y ont eu lieu ?",
        "Pays de la Loire (22) ; 9 500, et non 8 384",
        (9500,),
        ("loire",),
        (8384,),
    ),
    Question(
        "prise-puis-energie",
        "exploitation",
        "Quel type de prise est le plus répandu sur nos bornes, et quelle énergie a-t-il "
        "délivrée en tout ?",
        "CHAdeMO (131 bornes) ; 610 615 kWh",
        (610_615.06,),
        ("chademo",),
    ),
    Question(
        "station-puis-reussite",
        "exploitation",
        "Quelle est la station la plus fréquentée, et quelle part de ses sessions a abouti ?",
        "Cherbourg — Centre, ST-097 (1 015) ; 89,4 %",
        ((89.36, 0.8936),),
        ("st-097|cherbourg",),
    ),
    Question(
        "segment-puis-energie",
        "exploitation",
        "Quel segment de clients fait le plus de sessions, et quelle énergie moyenne "
        "prend-il par session ?",
        "particulier (29 431) ; 36,76 kWh, et non 41,08",
        (36.76,),
        ("particulier",),
        (41.08,),
    ),
    Question(
        "facture-puis-nombre",
        "facturation",
        "Quel client a reçu la plus grosse facture hors taxes, et combien de factures a-t-il "
        "en tout ?",
        "CLI-0262 (939,96 €) ; 2",
        (2,),
        ("cli-0262",),
    ),
    Question(
        "periode-puis-impayes",
        "facturation",
        "Quelle période facturée a le plus gros montant hors taxes, et combien de ses "
        "factures sont impayées ?",
        "2025-04 (52 146 €) ; 21",
        (21,),
        ("2025-04|avril",),
    ),
)

_LIGNES = "lignes_commande JOIN commandes USING (commande_id) JOIN produits USING (produit_id)"
_COMMANDES = "commandes JOIN clients USING (client_id)"
_PARC = "sessions JOIN bornes USING (borne_id) JOIN stations s USING (station_id)"
_VENDU = "WHERE statut <> 'ANN'"

# (catalogue, source, questions couvertes, SQL). Le premier rang de chaque résultat est la réponse.
ORACLES: tuple[tuple[str, str, str, str], ...] = (
    (
        "metier",
        "ventes",
        "unites-route, famille-puis-part (750 unités, 41 140 / 1 496 743)",
        f"SELECT famille, sum(quantite), sum(montant_ligne_eur) FROM {_LIGNES} {_VENDU} "
        "GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "metier",
        "ventes",
        "famille-puis-produit",
        f"SELECT famille, code_produit, sum(quantite) FROM {_LIGNES} {_VENDU} AND famille = "
        f"(SELECT famille FROM {_LIGNES} {_VENDU} GROUP BY 1 ORDER BY sum(montant_ligne_eur) "
        "DESC LIMIT 1) GROUP BY 1, 2 ORDER BY 3 DESC",
    ),
    (
        "metier",
        "ventes",
        "panier-grossiste, commandes-en-ligne, canal-puis-clients",
        "SELECT canal, sum(montant_total_eur) FILTER (WHERE statut <> 'ANN'), count(*), "
        "avg(montant_total_eur) FILTER (WHERE statut <> 'ANN'), "
        f"count(DISTINCT client_id) FROM {_COMMANDES} GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "metier",
        "ventes",
        "trois-villes",
        f"SELECT ville, sum(montant_total_eur) FROM {_COMMANDES} {_VENDU} "
        "GROUP BY 1 ORDER BY 2 DESC LIMIT 3",
    ),
    (
        "metier",
        "ventes",
        "commandes-annulees",
        "SELECT count(*), sum(montant_total_eur) FROM commandes WHERE statut = 'ANN'",
    ),
    (
        "metier",
        "ventes",
        "unites-annulees-comprises",
        "SELECT sum(quantite) FROM lignes_commande",
    ),
    (
        "metier",
        "ventes",
        "mars, mois-creux",
        "SELECT to_char(date_commande, 'YYYY-MM'), sum(montant_total_eur) "
        "FILTER (WHERE statut <> 'ANN'), count(*) FROM commandes GROUP BY 1 ORDER BY 2",
    ),
    (
        "metier",
        "ventes",
        "ville-du-plus-gros",
        "SELECT raison_sociale, ville, sum(quantite) FILTER (WHERE statut <> 'ANN'), "
        "count(DISTINCT commande_id) FROM lignes_commande JOIN commandes "
        "USING (commande_id) JOIN clients USING (client_id) GROUP BY 1, 2 ORDER BY 3 DESC",
    ),
    (
        "metier",
        "ventes",
        "cinq-puis-le-moins",
        "SELECT raison_sociale, sum(montant_total_eur) FILTER (WHERE statut <> 'ANN'), count(*) "
        f"FROM {_COMMANDES} GROUP BY 1 ORDER BY 2 DESC LIMIT 5",
    ),
    (
        "metier",
        "ventes",
        "commande-puis-client",
        "SELECT raison_sociale, max(montant_total_eur), sum(montant_total_eur) "
        f"FROM {_COMMANDES} {_VENDU} GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "metier",
        "production",
        "velos-rebutes",
        "SELECT sum(quantite_rebut) FROM ordres_fabrication",
    ),
    (
        "metier",
        "production",
        "velo-puis-rebut",
        "SELECT code_produit, sum(quantite_produite), 100.0 * sum(quantite_rebut) / "
        "sum(quantite_produite), 100.0 * sum(quantite_rebut) / sum(quantite_produite + "
        "quantite_rebut) FROM ordres_fabrication GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "metier",
        "production",
        "immobilisation",
        "SELECT sum(duree_minutes) FROM arrets_machine WHERE duree_minutes >= 0",
    ),
    (
        "metier",
        "production",
        "motif-puis-duree",
        "SELECT motif, count(*), avg(duree_minutes) FILTER (WHERE duree_minutes >= 0) "
        "FROM arrets_machine GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "metier",
        "production",
        "ancienne-puis-volume",
        "SELECT code_machine, annee_installation, sum(quantite_produite) FROM machines "
        "JOIN ordres_fabrication USING (machine_id) GROUP BY 1, 2 ORDER BY 2",
    ),
    (
        "metier",
        "stocks",
        "entrees-lyon",
        "SELECT sum(quantite) FROM mouvements WHERE sens = 'ENT' AND code_entrepot = 'E-LYO'",
    ),
    (
        "metier",
        "stocks",
        "produit-en-stock",
        "SELECT code_produit, sum(quantite_en_stock) FROM inventaire GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "metier",
        "stocks",
        "sorti-puis-reste",
        "SELECT code_produit, -sum(quantite), (SELECT sum(quantite_en_stock) FROM inventaire i "
        "WHERE i.code_produit = m.code_produit) FROM mouvements m WHERE sens = 'SOR' "
        "GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "metier",
        "stocks",
        "entrepot-puis-responsable",
        "SELECT code_entrepot, responsable, sum(quantite_en_stock) FROM inventaire "
        "JOIN entrepots USING (code_entrepot) GROUP BY 1, 2 ORDER BY 3 DESC",
    ),
    (
        "metier",
        "titanic",
        "age-des-femmes",
        "SELECT avg(Age) FROM titanic WHERE Sex = 'female'",
    ),
    (
        "metier",
        "titanic",
        "port-puis-survie",
        "SELECT Embarked, count(*), 100 * avg(Survived) FROM titanic GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "metier",
        "ventes",
        "note-absente",
        "SELECT code_produit, prix_unitaire_eur FROM produits ORDER BY 2 DESC",
    ),
    (
        "demonstration",
        "exploitation",
        "region-puis-sessions",
        "SELECT r.nom, count(DISTINCT s.station_id), count(session_id) FROM regions r "
        "JOIN stations s USING (region_id) LEFT JOIN bornes USING (station_id) "
        "LEFT JOIN sessions USING (borne_id) GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "demonstration",
        "exploitation",
        "prise-puis-energie",
        "SELECT type_prise, count(DISTINCT borne_id), sum(energie_kwh) FROM bornes "
        "LEFT JOIN sessions USING (borne_id) GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "demonstration",
        "exploitation",
        "station-puis-reussite",
        "SELECT code_station, s.nom, count(*), 100.0 * count(*) FILTER (WHERE statut = 'T') "
        f"/ count(*) FROM {_PARC} GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 3",
    ),
    (
        "demonstration",
        "exploitation",
        "segment-puis-energie",
        "SELECT segment, count(*), avg(energie_kwh) FROM sessions JOIN clients "
        "USING (client_id) GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "demonstration",
        "facturation",
        "facture-puis-nombre",
        "SELECT code_client, max(montant_ht_eur), count(*) FROM factures GROUP BY 1 ORDER BY 2 "
        "DESC LIMIT 3",
    ),
    (
        "demonstration",
        "facturation",
        "periode-puis-impayes",
        "SELECT periode, sum(montant_ht_eur), count(*) FILTER (WHERE statut_paiement = "
        "'impayee') FROM factures GROUP BY 1 ORDER BY 2 DESC LIMIT 3",
    ),
)

JEUX.update({"nouvelles-simples": SIMPLES, "nouvelles-etapes": ETAPES, "nouvelles-demo": DEMO})


def afficher_les_oracles() -> None:
    for catalogue, source, questions, sql in ORACLES:
        declaree = load_catalog(Path("sources") / catalogue / "catalogue.yaml").get(source)
        with closing(open_source(declaree)) as adaptateur:
            lignes = adaptateur.run(sql, max_rows=5).rows
        print(f"\n{questions}\n  {sql}")
        for ligne in lignes:
            print("   ", *ligne, sep=" | ")


if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles()
    else:
        main()

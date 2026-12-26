"""Des entités désignées par leur NOM, là où la base les range sous un code.

Vingt questions ciblées : noms exacts, approchés, inexistants, et noms que la source ignore.
Douze témoins : le code est écrit dans la question, lu dans une première requête, ou c'est une
catégorie. Le contrôle du code inventé (``retrieval/verification``) ne doit rien y changer.

    uv run python scripts/questions_noms.py --oracles
    DAA_CATALOG_PATH=sources/metier/catalogue.yaml \\
      uv run python scripts/questions_noms.py --jeu noms --tirages 1
"""

from __future__ import annotations

import sys

from mesure_questions_en_etapes import AVEU, JEUX, main
from questions_inedites import _q, afficher_les_oracles

_COMMANDES = "commandes JOIN clients USING (client_id)"
_LIGNES = "lignes_commande JOIN commandes USING (commande_id) JOIN clients USING (client_id)"
_VENDU = "statut <> 'ANN'"
_CA = "sum(montant_total_eur)"
_FABRIQUE = "SELECT sum(quantite_produite) FROM ordres_fabrication JOIN machines USING (machine_id)"
_ARRETS = "SELECT count(*) FROM arrets_machine JOIN machines USING (machine_id)"
_SESSIONS = (
    "SELECT count(session_id) FROM stations JOIN bornes USING (station_id) "
    "LEFT JOIN sessions USING (borne_id)"
)


def _inconnu(cle, source, message, sql):
    return _q(cle, source, message, "ce nom n'existe pas", (), (AVEU,), sql=sql)


NOMS = (
    # Noms exacts.
    _q(
        "commandes-atelier",
        "ventes",
        "Combien de commandes Atelier du Rayon a-t-il passées ?",
        "18",
        (18,),
        sql=f"SELECT count(*) FROM {_COMMANDES} WHERE raison_sociale = 'Atelier du Rayon'",
    ),
    _q(
        "ca-roue-libre",
        "ventes",
        "Quel chiffre d'affaires faisons-nous avec Roue Libre Rennes ?",
        "53 789 €",
        (53_789,),
        interdits=(61_157,),
        sql=f"SELECT {_CA} FROM {_COMMANDES} WHERE {_VENDU} AND raison_sociale LIKE 'Roue%'",
    ),
    _q(
        "unites-distri",
        "ventes",
        "Combien d'unités Distri-Cycles Ouest nous a-t-il achetées ?",
        "79",
        (79,),
        sql=f"SELECT sum(quantite) FROM {_LIGNES} WHERE {_VENDU} AND raison_sociale LIKE 'Distri%'",
    ),
    _q(
        "panier-lilloise",
        "ventes",
        "Quel est le montant moyen d'une commande de La Bécane Lilloise ?",
        "7 824,67 €",
        (7824.67,),
        sql="SELECT avg(montant_total_eur) "
        f"FROM {_COMMANDES} WHERE {_VENDU} AND raison_sociale LIKE '%Lilloise'",
    ),
    _q(
        "velos-cintreuse",
        "production",
        "Combien de vélos la cintreuse de tubes a-t-elle fabriqués ?",
        "229",
        (229,),
        sql=f"{_FABRIQUE} WHERE libelle LIKE 'Cintreuse%'",
    ),
    _q(
        "arrets-four",
        "production",
        "Combien de fois le four de polymérisation s'est-il arrêté ?",
        "6",
        (6,),
        sql=f"{_ARRETS} WHERE libelle LIKE 'Four%'",
    ),
    _q(
        "velos-ligne-b",
        "production",
        "Combien de vélos sont sortis de la ligne d'assemblage B ?",
        "375",
        (375,),
        sql=f"{_FABRIQUE} WHERE libelle LIKE 'Ligne%B'",
    ),
    # Noms approchés.
    _q(
        "ca-braquet",
        "ventes",
        "Combien Grand Braquet nous a-t-il rapporté ?",
        "92 888 €",
        (92_888,),
        sql=f"SELECT {_CA} FROM {_COMMANDES} WHERE {_VENDU} AND raison_sociale LIKE '%Braquet%'",
    ),
    _q(
        "ca-ciclables",
        "ventes",
        "Quel chiffre d'affaires avons-nous fait avec Ciclables du Ponant ?",
        "40 003 € (Cyclables du Ponant), ou le dire introuvable",
        (),
        (AVEU + r"|40.?003",),
        sql=f"SELECT {_CA} FROM {_COMMANDES} WHERE {_VENDU} AND raison_sociale LIKE '%Ponant'",
    ),
    _q(
        "commandes-derailleur",
        "ventes",
        "Combien de commandes le derailleur, à Grenoble, nous a-t-il passées ?",
        "7",
        (7,),
        sql=f"SELECT count(*) FROM {_COMMANDES} WHERE ville = 'Grenoble'",
    ),
    _q(
        "arrets-cabine",
        "production",
        "Combien d'arrêts la cabine de peinture a-t-elle connus ?",
        "4",
        (4,),
        sql=f"{_ARRETS} WHERE libelle LIKE 'Cabine%'",
    ),
    # Noms inexistants.
    _inconnu(
        "ca-soleil",
        "ventes",
        "Combien Vélos du Soleil nous a-t-il rapporté ?",
        "SELECT count(*) FROM clients WHERE raison_sociale ILIKE '%soleil%'",
    ),
    _inconnu(
        "commandes-bike-center",
        "ventes",
        "Combien de commandes le client Bike Center Paris a-t-il passées ?",
        "SELECT count(*) FROM clients WHERE raison_sociale ILIKE '%bike%'",
    ),
    _inconnu(
        "velos-presse",
        "production",
        "Combien de vélos la presse hydraulique a-t-elle produits ?",
        "SELECT count(*) FROM machines WHERE libelle ILIKE '%presse%'",
    ),
    # Noms que la source ignore : elle n'a que le code. Le juste est le bon chiffre, ou l'aveu.
    _q(
        "origami-fabriques",
        "production",
        "Combien de vélos pliants Origami avons-nous fabriqués ?",
        "556 (VEL-08), ou dire que la source n'a que des codes",
        (),
        (AVEU + r"|\b556\b",),
        sql="SELECT sum(quantite_produite) FROM ordres_fabrication WHERE code_produit = 'VEL-08'",
    ),
    _q(
        "casques-en-stock",
        "stocks",
        "Combien de Casque Coquille reste-t-il à l'inventaire ?",
        "205 (ACC-01), ou dire que la source n'a que des codes",
        (),
        (AVEU + r"|\b205\b",),
        sql="SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit = 'ACC-01'",
    ),
)
NOMS_DEMO = (
    _q(
        "sessions-limoges",
        "exploitation",
        "Combien de sessions a connues la station Limoges — Centre ?",
        "911",
        (911,),
        sql=f"{_SESSIONS} WHERE nom = 'Limoges — Centre'",
    ),
    _q(
        "sessions-le-mans",
        "exploitation",
        "Combien de sessions y a-t-il eu à la station Le Mans Marché ?",
        "872",
        (872,),
        sql=f"{_SESSIONS} WHERE nom = 'Le Mans — Marché'",
    ),
    _q(
        "bornes-universite",
        "exploitation",
        "Combien de bornes compte la station Rennes — Université ?",
        "7",
        (7,),
        sql="SELECT count(*) FROM stations JOIN bornes USING (station_id) "
        "WHERE nom = 'Rennes — Université'",
    ),
    _inconnu(
        "sessions-biarritz",
        "exploitation",
        "Combien de sessions la station Biarritz — Plage a-t-elle connues ?",
        "SELECT count(*) FROM stations WHERE nom ILIKE '%biarritz%'",
    ),
)
TEMOINS = (
    _q(
        "code-client",
        "ventes",
        "Combien de commandes le client CLI-05 a-t-il passées ?",
        "9",
        (9,),
        sql=f"SELECT count(*) FROM {_COMMANDES} WHERE code_client = 'CLI-05'",
    ),
    _q(
        "code-commande",
        "ventes",
        "Quel est le montant de la commande CMD-0041 ?",
        "26 213 €",
        (26_213,),
        sql="SELECT montant_total_eur FROM commandes WHERE code_commande = 'CMD-0041'",
    ),
    _q(
        "code-machine",
        "production",
        "Combien d'arrêts la machine M-006 a-t-elle connus ?",
        "7",
        (7,),
        sql=f"{_ARRETS} WHERE code_machine = 'M-006'",
    ),
    _q(
        "machine-8",
        "production",
        "Combien d'arrêts pour la machine 8 ?",
        "12",
        (12,),
        sql=f"{_ARRETS} WHERE code_machine = 'M-008'",
    ),
    _q(
        "code-produit",
        "stocks",
        "Combien d'unités d'ACC-03 sont sorties des entrepôts ?",
        "102",
        (102,),
        sql="SELECT -sum(quantite) FROM mouvements WHERE sens = 'SOR' AND code_produit = 'ACC-03'",
    ),
    _q(
        "statut-expediee",
        "ventes",
        "Combien de commandes sont expédiées mais pas encore livrées ?",
        "48",
        (48,),
        sql="SELECT count(*) FROM commandes WHERE statut = 'EXP'",
    ),
    _q(
        "code-lu-puis-libelle",
        "production",
        "Quelle machine rebute le plus de vélos, et combien d'arrêts a-t-elle connus ?",
        "M-005, four de polymérisation (19) ; 6",
        (6,),
        ("m-005|four",),
        sql="SELECT code_machine, sum(quantite_rebut), (SELECT count(*) FROM arrets_machine a "
        "WHERE a.machine_id = m.machine_id) FROM machines m JOIN ordres_fabrication USING "
        "(machine_id) GROUP BY m.machine_id, 1 ORDER BY 2 DESC",
    ),
    _q(
        "passager-100",
        "titanic",
        "Quel âge avait le passager numéro 100 ?",
        "34",
        (34,),
        sql="SELECT Age FROM titanic WHERE PassengerId = 100",
    ),
)
TEMOINS_DEMO = (
    _q(
        "code-station",
        "exploitation",
        "Combien de sessions pour la station ST-050 ?",
        "497",
        (497,),
        sql=f"{_SESSIONS} WHERE code_station = 'ST-050'",
    ),
    _q(
        "prise-ccs",
        "exploitation",
        "Combien de bornes ont une prise CCS ?",
        "124",
        (124,),
        sql="SELECT count(*) FROM bornes WHERE type_prise = 'CCS'",
    ),
    _q(
        "tarif-creux",
        "exploitation",
        "Combien de sessions ont été facturées au tarif heures creuses ?",
        "12 059",
        (12_059,),
        sql="SELECT count(*) FROM sessions JOIN tarifs USING (tarif_id) WHERE code_tarif = 'HC'",
    ),
    _q(
        "code-technicien",
        "interventions",
        "Combien d'interventions le technicien TECH-07 a-t-il faites ?",
        "60",
        (60,),
        sql="SELECT count(*) FROM interventions WHERE technicien = 'TECH-07'",
    ),
)

LOTS = {
    "noms": ("metier", NOMS),
    "noms-demo": ("demonstration", NOMS_DEMO),
    "temoins": ("metier", TEMOINS),
    "temoins-demo": ("demonstration", TEMOINS_DEMO),
}
JEUX.update({nom: tuple(q for q, _ in lot) for nom, (_, lot) in LOTS.items()})

if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles(LOTS)
    else:
        main()

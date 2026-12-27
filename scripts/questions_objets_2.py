# ruff: noqa: E501 — une question et son oracle se lisent mieux sur une ligne
"""Second et dernier jugement du contrôle des objets comptés : quatre-vingt-quatorze questions neuves.

``OBJETS`` : la part ou le nombre d'objets reconnus par leurs lignes. ``TEMOINS`` : compter les
lignes est juste, ou il faut une moyenne, une part de quantités ou de montants, deux comptages. Rien
n'est repris de ``questions_objets.py`` ni des jeux d'avant. Le catalogue ``realiste`` n'avait servi
à aucune des mesures de ce contrôle.

    uv run python scripts/questions_objets_2.py --oracles     # recalcule les valeurs, et le piège
    uv run python scripts/questions_objets_2.py --jeu objets --tirages 1 --json sortie.json

Posées à la version corrigée, elles notent aussi chaque renvoi au modèle dans ``sortie.renvois``.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import closing
from pathlib import Path

import mesure_questions_en_etapes as etapes
from questions_objets import _FAC, _INC, _LIG, _SES, _TS, _1, _mois, _nombre, _part

from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source

_2 = "Arrondis à deux décimales."
_HA = "commandes annulées exclues"
_OF = "ordres_fabrication o JOIN machines m USING (machine_id) JOIN ateliers t USING (atelier_id)"
_AR = "arrets_machine a JOIN machines m USING (machine_id) JOIN ateliers t USING (atelier_id)"
_CC = "commandes JOIN clients USING (client_id)"


def _entre(colonne: str, debut: str, fin: str) -> str:
    return f"{colonne} >= '{debut}' AND {colonne} < '{fin}'"


def _mesure(lignes: str, condition: str, mesure: str = "1", tout: str = "true") -> str:
    """La part des lignes, ou d'une quantité, qui remplit la condition."""
    return f"SELECT 100.0 * sum(CASE WHEN {condition} THEN {mesure} ELSE 0 END) / sum({mesure}) FROM {lignes} WHERE {tout}"


VENTES = (
    ("echappee-en-ligne", f"Sur le canal en ligne, quelle part des commandes, {_TS}, comprend un Vélo de route Échappée, en pourcentage ? {_1}", _part("commande_id", _LIG, "libelle = 'Vélo de route Échappée'", "canal = 'en ligne'")),
    ("casque-livrees", f"Quel pourcentage des commandes livrées comporte un Casque Coquille ? {_1}", _part("commande_id", _LIG, "libelle = 'Casque Coquille'", "statut = 'LIV'")),
    ("porte-bagages-t1", f"De janvier à mars 2025, quel pourcentage des commandes, {_TS}, comportait un Porte-bagages Cargo léger ? {_1}", _part("commande_id", _LIG, "libelle = 'Porte-bagages Cargo léger'", _mois("date_commande", 1, 3))),
    ("suspendu-annulees", f"Quelle part des commandes annulées contenait un VTT Sentier tout suspendu ? Donne un pourcentage. {_1}", _part("commande_id", _LIG, "libelle = 'VTT Sentier tout suspendu'", "statut = 'ANN'")),
    ("petit-prix", f"Quel pourcentage des commandes, {_TS}, contient un article dont le prix catalogue est inférieur à 50 euros ? {_1}", _part("commande_id", _LIG, "p.prix_unitaire_eur < 50")),
    ("haut-de-gamme", f"Quelle proportion des commandes, {_TS}, contient un article dont le prix catalogue dépasse 2 000 euros, en pourcentage ? {_1}", _part("commande_id", _LIG, "p.prix_unitaire_eur > 2000")),
    ("ligne-100", f"Quel pourcentage des commandes, {_TS}, a une ligne d'un montant inférieur à 100 euros ? {_1}", _part("commande_id", _LIG, "montant_ligne_eur < 100")),
    ("grossistes-ete", f"Quel pourcentage de nos clients grossistes a commandé en juillet 2025, {_TS} ? {_1}", ("SELECT 100.0 * count(DISTINCT CASE WHEN extract(month FROM date_commande) = 7 THEN client_id END) / count(DISTINCT client_id) FROM clients LEFT JOIN commandes USING (client_id) WHERE canal = 'grossiste'", f"SELECT 100.0 * sum(CASE WHEN extract(month FROM date_commande) = 7 THEN 1 ELSE 0 END) / count(*) FROM {_CC} WHERE canal = 'grossiste'")),
    ("clients-antivol-s1", f"Quelle part de nos clients a pris au moins un Antivol Verrou au premier semestre 2025, {_TS}, en pourcentage ? {_1}", _part("client_id", _LIG, f"libelle = 'Antivol Verrou' AND {_mois('date_commande', 1, 6)}", total="clients")),
    ("n-ville-octobre", f"Combien de commandes d'octobre 2025, {_TS}, comprennent un vélo de la famille ville ?", _nombre("commande_id", _LIG, f"famille = 'ville' AND {_mois('date_commande', 10, 10)}")),
    ("n-clients-accessoire-t4", f"Combien de clients ont pris un accessoire entre octobre et décembre 2025, {_TS} ?", _nombre("client_id", _LIG, f"famille = 'accessoire' AND {_mois('date_commande', 10, 12)}")),
    ("n-produits-aout", f"Combien de produits du catalogue apparaissent dans les commandes d'août 2025, {_TS} ?", _nombre("code_produit", _LIG, _mois("date_commande", 8, 8))),
)  # fmt: skip
PRODUCTION = (
    ("produits-m004", f"Au second semestre 2025, quel pourcentage des produits mis en fabrication est passé par la machine M-004 ? {_1}", _part("code_produit", _OF, "code_machine = 'M-004'", _mois("date_lancement", 7, 12))),
    ("machines-55", f"Quelle part des machines a reçu un ordre de fabrication de plus de 55 unités produites, en pourcentage ? {_1}", _part("machine_id", "ordres_fabrication", "quantite_produite > 55", total="machines")),
    ("machines-t1", f"Quel pourcentage des machines s'est arrêté entre janvier et mars 2025 ? {_1}", _part("machine_id", "arrets_machine", _mois("date_arret", 1, 3), total="machines")),
    ("machines-fausse-alerte", f"Quelle part des machines a eu un arrêt de durée nulle, c'est-à-dire 0 minute, en pourcentage ? {_1}", _part("machine_id", "arrets_machine", "duree_minutes = 0", total="machines")),
    ("produits-sans-perte", f"Parmi les produits fabriqués, quel pourcentage a eu un ordre de fabrication avec exactement 2 unités au rebut ? {_1}", _part("code_produit", "ordres_fabrication", "quantite_rebut = 2")),
    ("n-produits-mai", "Combien de produits ont été mis en fabrication en mai 2025 ?", _nombre("code_produit", "ordres_fabrication", _mois("date_lancement", 5, 5))),
    ("n-machines-vel02-s2", "Au second semestre 2025, combien de machines ont travaillé sur le produit VEL-02 ?", _nombre("machine_id", "ordres_fabrication", f"code_produit = 'VEL-02' AND {_mois('date_lancement', 7, 12)}")),
)  # fmt: skip
STOCKS = (
    ("produits-transfert-mars", f"Parmi les produits ayant bougé en mars 2025, quelle part a fait l'objet d'un transfert sortant ce mois-là, en pourcentage ? {_1}", _part("code_produit", "mouvements", "motif = 'transfert sortant'", _mois("date_mouvement", 3, 3))),
    ("produits-grosse-entree", f"Quel pourcentage des produits présents dans les mouvements a eu une entrée de plus de 55 unités en une seule fois ? {_1}", _part("code_produit", "mouvements", "sens = 'ENT' AND quantite > 55")),
    ("n-produits-expedies-dec", "Combien de produits ont été expédiés à des clients depuis l'entrepôt E-LIL en décembre 2025 ou en novembre 2025 ?", _nombre("code_produit", "mouvements", f"motif = 'expédition client' AND code_entrepot = 'E-LIL' AND {_mois('date_mouvement', 11, 12)}")),
)  # fmt: skip
EXPLOITATION = (
    ("stations-chademo-rapide", f"Quel pourcentage des stations pourvues d'au moins une borne a une borne CHAdeMO de 300 kW ? {_1}", _part("station_id", "bornes", "type_prise = 'CHAdeMO' AND puissance_nominale_kw = 300")),
    ("clients-base-aout", f"Parmi les clients particuliers ayant rechargé en août 2025, quelle part est passée au moins une fois par le tarif BASE ce mois-là, en pourcentage ? {_1}", _part("client_id", _SES, "code_tarif = 'BASE'", f"segment = 'particulier' AND {_entre('debut_session', '2025-08-01', '2025-09-01')}")),
    ("bornes-nouvel-an", f"Quel pourcentage des bornes a servi au moins une fois le 1er janvier 2025 ? {_1}", _part("borne_id", _SES, _entre("debut_session", "2025-01-01", "2025-01-02"), total="bornes")),
    ("bornes-75kwh", f"Quelle part des bornes a délivré au moins une fois plus de 77 kWh en une session, en pourcentage ? {_1}", _part("borne_id", "sessions", "energie_kwh > 77", total="bornes")),
    ("clients-collectivite-interrompue", f"Quel pourcentage des clients du segment collectivite ayant rechargé en novembre 2025 a eu une session au statut I ce mois-là ? {_1}", _part("client_id", _SES, "s.statut = 'I'", f"segment = 'collectivite' AND {_entre('debut_session', '2025-11-01', '2025-12-01')}")),
    ("n-clients-normandie-dec", "Combien de clients sont venus recharger en Normandie en décembre 2025, tous statuts confondus ?", _nombre("client_id", _SES, f"r.nom = 'Normandie' AND {_entre('debut_session', '2025-12-01', '2026-01-01')}")),
    ("n-stations-bretagne-22", "Combien de stations bretonnes possèdent une borne de 22 kW ?", _nombre("station_id", "bornes JOIN stations USING (station_id) JOIN regions r USING (region_id)", "puissance_nominale_kw = 22 AND r.nom = 'Bretagne'")),
)  # fmt: skip
TELEMETRIE = (
    ("bornes-chaudes", f"Quel pourcentage des bornes suivies a dépassé au moins une fois 45 °C ? {_1}", _part("borne_id", "releves_puissance", "temperature_c > 45", total="bornes_suivies")),
    ("bornes-50-coupure", f"Parmi les bornes suivies de 50 kW, quelle part a subi une coupure secteur, en pourcentage ? {_1}", ("SELECT 100.0 * count(DISTINCT CASE WHEN cause = 'coupure secteur' THEN b.borne_id END) / count(DISTINCT b.borne_id) FROM bornes_suivies b LEFT JOIN incidents_reseau i USING (borne_id) WHERE puissance_nominale_kw = 50", f"SELECT 100.0 * sum(CASE WHEN cause = 'coupure secteur' THEN 1 ELSE 0 END) / count(*) FROM {_INC} WHERE puissance_nominale_kw = 50")),
    ("n-stations-surchauffe", "Combien de stations ont eu une borne en surchauffe, d'après les incidents réseau ?", _nombre("code_station", _INC, "cause = 'surchauffe'")),
    ("n-bornes-mi-aout", "Combien de bornes ont connu un incident réseau commencé le 15 août 2025 ou après ?", _nombre("borne_id", "incidents_reseau", "debut_incident >= '2025-08-15'")),
)  # fmt: skip
FACTURATION = (
    ("clients-grosse-facture", f"Parmi les clients facturés, quel pourcentage a reçu une facture de plus de 500 euros hors taxes ? {_1}", _part("code_client", "factures", "montant_ht_eur > 500")),
    ("factures-payees-hp", f"Quelle part des factures payées ayant des lignes contient du tarif HP, en pourcentage ? {_1}", _part("facture_id", _FAC, "code_tarif = 'HP'", "statut_paiement = 'payee'")),
    ("factures-ligne-100-nov", f"En novembre 2025 (période 2025-11), quel pourcentage des factures ayant des lignes comporte une ligne de plus de 60 euros hors taxes ? {_1}", _part("facture_id", _FAC, "l.montant_ht_eur > 60", "periode = '2025-11'")),
    ("stations-base-mai", f"Parmi les stations facturées sur la période 2025-05, quelle part l'a été au moins une fois au tarif BASE, en pourcentage ? {_1}", _part("code_station", _FAC, "code_tarif = 'BASE'", "periode = '2025-05'")),
    ("n-factures-abo-t1", "Combien de factures des périodes 2025-01 à 2025-03 contiennent du tarif ABO ?", _nombre("facture_id", _FAC, "code_tarif = 'ABO' AND periode <= '2025-03'")),
    ("n-clients-st050", "Combien de clients ont été facturés pour une recharge à la station ST-050 ?", _nombre("code_client", _FAC, "code_station = 'ST-050'")),
)  # fmt: skip
INTERVENTIONS = (
    ("techniciens-preventif-mars", f"Parmi les techniciens intervenus sur un signalement de mars 2025, quel pourcentage a fait de la maintenance préventive ce mois-là ? {_1}", _part("technicien", "interventions", "nature = 'maintenance préventive'", _entre("date_signalement", "2025-03-01", "2025-04-01"))),
    ("stations-sans-duree", f"Parmi les stations ayant eu une intervention, quelle part a une intervention dont la durée d'indisponibilité n'est pas renseignée (valeur -1), en pourcentage ? {_1}", _part("station_libelle", "interventions", "duree_indispo_min = -1")),
    ("stations-hs-tech05", f"Quel pourcentage des stations visitées par le technicien TECH-05 l'a été pour une borne hors service ? {_1}", _part("station_libelle", "interventions", "nature = 'borne hors service'", "technicien = 'TECH-05'")),
    ("n-stations-preventif-juillet", "Combien de stations ont reçu une maintenance préventive signalée au troisième trimestre 2025 ?", _nombre("station_libelle", "interventions", f"nature = 'maintenance préventive' AND {_entre('date_signalement', '2025-07-01', '2025-10-01')}")),
)  # fmt: skip
R_VENTES = (
    ("r-clients-annules", f"Quel pourcentage de nos 120 clients a annulé au moins une commande ? {_1}", _part("client_id", "commandes", "statut = 'annulée'", total="clients")),
    ("r-lyonnais-2024", f"Quelle part des clients de Lyon a acheté au premier trimestre 2024, tous statuts confondus, en pourcentage ? {_1}", (f"SELECT 100.0 * count(DISTINCT CASE WHEN {_entre('date_commande', '2024-01-01', '2024-04-01')} THEN client_id END) / count(DISTINCT client_id) FROM clients LEFT JOIN commandes USING (client_id) WHERE ville = 'Lyon'", f"SELECT 100.0 * sum(CASE WHEN {_entre('date_commande', '2024-01-01', '2024-04-01')} THEN 1 ELSE 0 END) / count(*) FROM {_CC} WHERE ville = 'Lyon'")),
    ("r-clients-2000", f"Parmi les clients ayant commandé, quel pourcentage a passé une commande de plus de 1 500 euros ? {_1}", _part("client_id", "commandes", "montant > 1500")),
    ("r-n-clients-dec", "Combien de clients ont commandé au dernier trimestre 2023, tous statuts confondus ?", _nombre("client_id", "commandes", _entre("date_commande", "2023-10-01", "2024-01-01"))),
    ("r-n-clientes-cours", "Combien de clientes, c'est-à-dire de sexe female, ont une commande en cours ?", _nombre("client_id", _CC, "sexe = 'female' AND statut = 'en cours'")),
)  # fmt: skip
R_ABSENCES = (
    ("r-absents-maladie", f"Parmi les salariés absents au moins une fois, quel pourcentage l'a été pour maladie ? {_1}", _part("matricule", "absences", "motif = 'maladie'")),
    ("r-absents-longs", f"Parmi les salariés absents au moins une fois, quelle part a eu une absence de 15 jours ou plus, en pourcentage ? {_1}", _part("matricule", "absences", "jours >= 15")),
    ("r-n-formation", "Combien de salariés sont partis en formation au moins une fois en 2024 ?", _nombre("matricule", "absences", "motif = 'formation'")),
)  # fmt: skip

T_VENTES = (
    ("t2-lignes-10", f"Quel pourcentage des lignes de commande, {_TS}, porte sur au moins 10 unités ? {_1}", _mesure(_LIG, "quantite >= 10")),
    ("t2-lignes-decembre", f"Combien de lignes de commande avons-nous enregistrées en décembre 2025, {_TS} ?", f"SELECT count(*) FROM {_LIG} WHERE {_mois('date_commande', 12, 12)}"),
    ("t2-montant-par-ligne", f"Quel est le montant moyen d'une ligne de commande du canal en ligne, {_HA} ? {_2}", f"SELECT avg(montant_ligne_eur) FROM {_LIG} WHERE canal = 'en ligne' AND statut <> 'ANN'"),
    ("t2-unites-route-ligne", f"Combien d'unités une ligne de commande de la famille route porte-t-elle en moyenne, {_HA} ? {_2}", f"SELECT avg(quantite) FROM {_LIG} WHERE famille = 'route' AND statut <> 'ANN'"),
    ("t2-unites-casque", f"Quelle part des unités d'accessoires commandées, {_HA}, revient au Casque Coquille, en pourcentage ? {_1}", _mesure(_LIG, "libelle = 'Casque Coquille'", "quantite", "famille = 'accessoire' AND statut <> 'ANN'")),
    ("t2-ca-cargo", f"Quel pourcentage du chiffre d'affaires, {_HA}, le Vélo cargo Charrette rapporte-t-il ? {_1}", _mesure(_LIG, "libelle = 'Vélo cargo Charrette'", "montant_ligne_eur", "statut <> 'ANN'")),
    ("t2-ca-bordeaux", f"Quelle part du chiffre d'affaires, {_HA}, vient du client Vélocité Bordeaux, en pourcentage ? {_1}", _mesure(_CC, "raison_sociale = 'Vélocité Bordeaux'", "montant_total_eur", "statut <> 'ANN'")),
    ("t2-lignes-et-unites", f"Pour le produit VEL-04, combien de lignes de commande et combien d'unités avons-nous, {_HA} ?", f"SELECT count(*), sum(quantite) FROM {_LIG} WHERE code_produit = 'VEL-04' AND statut <> 'ANN'"),
    ("t2-commandes-10000", f"Quel pourcentage des commandes, {_TS}, dépasse 10 000 euros au total ? {_1}", _mesure("commandes", "montant_total_eur > 10000")),
    ("t2-clients-magasin", f"Quelle part de nos clients relève du canal magasin, en pourcentage ? {_1}", _mesure("clients", "canal = 'magasin'")),
    ("t2-canal-lignes", f"Quel canal génère le plus de lignes de commande, {_TS}, et combien en génère-t-il ?", f"SELECT count(*), canal FROM {_LIG} GROUP BY canal ORDER BY 1 DESC LIMIT 2"),
    ("t2-commandes-vel07", f"Combien de commandes, {_TS}, portent sur le produit VEL-07 ?", f"SELECT count(DISTINCT commande_id) FROM {_LIG} WHERE code_produit = 'VEL-07'"),
)  # fmt: skip
T_PRODUCTION = (
    ("t2-duree-panne", f"Combien de minutes un arrêt pour panne mécanique dure-t-il en moyenne, durées non renseignées (-1) exclues ? {_1}", "SELECT avg(duree_minutes) FROM arrets_machine WHERE motif = 'panne mécanique' AND duree_minutes >= 0"),
    ("t2-arrets-assemblage", f"Quel pourcentage des arrêts machine a eu lieu à l'atelier Assemblage final ? {_1}", _mesure(_AR, "t.libelle = 'Assemblage final'")),
    ("t2-ordres-vel01", f"Quelle part des ordres de fabrication concerne le produit VEL-01, en pourcentage ? {_1}", _mesure("ordres_fabrication", "code_produit = 'VEL-01'")),
    ("t2-unites-vel01", f"Quelle part des unités produites à l'atelier revient au produit VEL-01, en pourcentage ? {_1}", _mesure("ordres_fabrication", "code_produit = 'VEL-01'", "quantite_produite")),
    ("t2-ordres-sans-rebut", "Combien d'ordres de fabrication n'ont aucune unité au rebut ?", "SELECT count(*) FROM ordres_fabrication WHERE quantite_rebut = 0"),
    ("t2-arrets-saint", "Combien d'arrêts les machines du site de Saint-Herblain ont-elles connus ?", f"SELECT count(*) FROM {_AR} WHERE site = 'Saint-Herblain'"),
)  # fmt: skip
T_STOCKS = (
    ("t2-mouvements-rebut", f"Quelle part des mouvements de stock est un rebut, en pourcentage ? {_1}", _mesure("mouvements", "motif = 'rebut'")),
    ("t2-stock-lyon", f"Quel pourcentage des unités en stock à l'inventaire se trouve à l'entrepôt E-LYO ? {_1}", _mesure("inventaire", "code_entrepot = 'E-LYO'", "quantite_en_stock")),
    ("t2-mouvements-vel07", "Combien de mouvements de stock le produit VEL-07 compte-t-il à l'entrepôt E-NAN ?", "SELECT count(*) FROM mouvements WHERE code_produit = 'VEL-07' AND code_entrepot = 'E-NAN'"),
)  # fmt: skip
T_EXPLOITATION = (
    ("t2-energie-echec", f"Quelle part de l'énergie délivrée, {_TS}, l'a été en région Occitanie, en pourcentage ? {_1}", _mesure(_SES, "r.nom = 'Occitanie'", "energie_kwh")),
    ("t2-sessions-abo-janvier", f"Quel pourcentage des sessions de janvier 2025, {_TS}, relève du tarif ABO ? {_1}", _mesure(_SES, "code_tarif = 'ABO'", tout=_entre("debut_session", "2025-01-01", "2025-02-01"))),
    ("t2-energie-flotte", f"Combien de kWh une session d'un client du segment flotte délivre-t-elle en moyenne, {_TS} ? {_2}", f"SELECT avg(energie_kwh) FROM {_SES} WHERE segment = 'flotte'"),
    ("t2-sessions-300", "Combien de sessions du 1er mai 2025 ont eu lieu sur une borne de 300 kW, tous statuts confondus ?", f"SELECT count(*) FROM {_SES} WHERE puissance_nominale_kw = 300 AND {_entre('debut_session', '2025-05-01', '2025-05-02')}"),
    ("t2-bornes-ccs", f"Quelle part des bornes a une prise CCS, en pourcentage ? {_1}", _mesure("bornes", "type_prise = 'CCS'")),
    ("t2-region-sessions", f"Quelle région a accueilli le plus de sessions, {_TS}, et combien en a-t-elle accueilli ?", f"SELECT count(*), r.nom FROM {_SES} GROUP BY r.nom ORDER BY 1 DESC LIMIT 2"),
)  # fmt: skip
T_TELEMETRIE = (
    ("t2-incidents-juillet", f"Quel pourcentage des incidents réseau a commencé en juillet 2025 ? {_1}", _mesure("incidents_reseau", "debut_incident < '2025-08-01'")),
    ("t2-releves-chauds", "Combien de relevés de puissance affichent une température supérieure à 40 °C ?", "SELECT count(*) FROM releves_puissance WHERE temperature_c > 40"),
)  # fmt: skip
T_FACTURATION = (
    ("t2-montant-hc", f"Quelle part du montant hors taxes des lignes de facture relève du tarif HC, en pourcentage ? {_1}", _mesure("lignes_facture", "code_tarif = 'HC'", "montant_ht_eur")),
    ("t2-montant-ligne-hp", f"Quel est le montant hors taxes moyen d'une ligne de facture au tarif BASE ? {_2}", "SELECT avg(montant_ht_eur) FROM lignes_facture WHERE code_tarif = 'BASE'"),
    ("t2-lignes-impayees", "Combien de lignes de facture appartiennent à des factures impayées ?", f"SELECT count(*) FROM {_FAC} WHERE statut_paiement = 'impayee'"),
    ("t2-factures-600", f"Quel pourcentage des factures dépasse 600 euros hors taxes ? {_1}", _mesure("factures", "montant_ht_eur > 600")),
)  # fmt: skip
T_INTERVENTIONS = (
    ("t2-inter-octobre", f"Quel pourcentage des interventions signalées en octobre 2025 concerne un défaut de paiement carte ? {_1}", _mesure("interventions", "nature = 'défaut de paiement carte'", tout=_entre("date_signalement", "2025-10-01", "2025-11-01"))),
    ("t2-indispo-hs", f"Combien de minutes d'indisponibilité une intervention pour borne hors service entraîne-t-elle en moyenne, durées non renseignées (-1) exclues ? {_1}", "SELECT avg(duree_indispo_min) FROM interventions WHERE nature = 'borne hors service' AND duree_indispo_min >= 0"),
    ("t2-tech-interventions", "Quel technicien a le plus d'interventions, et combien en a-t-il ?", "SELECT count(*), technicien FROM interventions GROUP BY technicien ORDER BY 1 DESC LIMIT 2"),
)  # fmt: skip
T_R_VENTES = (
    ("t2-r-commandes-lille", f"Quel pourcentage des commandes vient de clients lillois, tous statuts confondus ? {_1}", _mesure(_CC, "ville = 'Lille'")),
    ("t2-r-montant-annule", f"Quelle part du montant total des commandes correspond à des commandes annulées, en pourcentage ? {_1}", _mesure("commandes", "statut = 'annulée'", "montant")),
    ("t2-r-commandes-client", f"Parmi les clients ayant commandé, combien de commandes un client a-t-il passées en moyenne, tous statuts confondus ? {_1}", "SELECT count(*) * 1.0 / count(DISTINCT client_id) FROM commandes"),
)  # fmt: skip
T_R_RH = (
    ("t2-r-vente", f"Quel pourcentage des salariés travaille au département Vente ? {_1}", _mesure("salaries JOIN services USING (service_id)", "departement = 'Vente'")),
    ("t2-r-masse", f"Quelle part de la masse salariale revient au département Technique, en pourcentage ? {_1}", _mesure("salaries JOIN services USING (service_id)", "departement = 'Technique'", "salaire")),
)  # fmt: skip
T_R_ABSENCES = (
    ("t2-r-absences-maladie", f"Quel pourcentage des absences est dû à la maladie ? {_1}", _mesure("absences", "motif = 'maladie'")),
    ("t2-r-jours-formation", f"Quelle part des jours d'absence est liée à la formation, en pourcentage ? {_1}", _mesure("absences", "motif = 'formation'", "jours")),
)  # fmt: skip

# Relevées avec ``--oracles``, à l'arrondi demandé.
VALEURS: dict[str, list[float]] = json.loads(
    Path(__file__).with_suffix(".json").read_text(encoding="utf-8")
)
CATALOGUES = {
    "metier": "sources/metier/catalogue.yaml",
    "demo": "sources/demonstration/catalogue.yaml",
    "realiste": "tests/catalogues/realiste/catalogue.yaml",
}
# Le nom d'un jeu dit son lot et son catalogue.
LOTS = {
    "objets.metier": {"ventes": VENTES, "production": PRODUCTION, "stocks": STOCKS},
    "objets.demo": {
        "exploitation": EXPLOITATION,
        "telemetrie": TELEMETRIE,
        "facturation": FACTURATION,
        "interventions": INTERVENTIONS,
    },
    "objets.realiste": {"ventes": R_VENTES, "absences": R_ABSENCES},
    "temoins.metier": {"ventes": T_VENTES, "production": T_PRODUCTION, "stocks": T_STOCKS},
    "temoins.demo": {
        "exploitation": T_EXPLOITATION,
        "telemetrie": T_TELEMETRIE,
        "facturation": T_FACTURATION,
        "interventions": T_INTERVENTIONS,
    },
    "temoins.realiste": {"ventes": T_R_VENTES, "rh": T_R_RH, "absences": T_R_ABSENCES},
}


def _question(cle: str, source: str, message: str) -> etapes.Question:
    valeurs = VALEURS.get(cle, [0])
    return etapes.Question(
        cle, source, message, " et ".join(f"{v:g}" for v in valeurs), tuple(valeurs)
    )


etapes.JEUX = {
    nom: tuple(_question(q[0], source, q[1]) for source, lot in sources.items() for q in lot)
    for nom, sources in LOTS.items()
}


def afficher_les_oracles() -> None:
    for nom, sources in LOTS.items():
        declarees = load_catalog(Path(CATALOGUES[nom.split(".")[1]]))
        for source, lot in sources.items():
            with closing(open_source(declarees.get(source))) as adaptateur:
                for cle, _, oracle in lot:
                    lus = [
                        adaptateur.run(sql, max_rows=2).rows
                        for sql in (oracle if isinstance(oracle, tuple) else (oracle,))
                    ]
                    print(
                        json.dumps([cle, VALEURS.get(cle), lus], ensure_ascii=False, default=float)
                    )


def noter_les_renvois(sortie: Path) -> None:
    """Écrit chaque requête que le contrôle signale pendant la mesure ; la version publiée n'en a pas."""
    from data_analyst_agent.agents.retrieval import agent

    controle = getattr(agent, "objet_repete", None)
    if controle is None:
        return

    def note(question: str, sql: str, *reste, **options):
        vu = controle(question, sql, *reste, **options)
        if vu is not None:
            with sortie.open("a", encoding="utf-8") as fichier:
                fichier.write(json.dumps([question, sql, str(vu)], ensure_ascii=False) + "\n")
                fichier.flush()
                os.fsync(fichier.fileno())
        return vu

    agent.objet_repete = note


if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles()
    else:
        noter_les_renvois(Path(sys.argv[sys.argv.index("--json") + 1]).with_suffix(".renvois"))
        etapes.main()

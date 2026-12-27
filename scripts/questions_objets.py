# ruff: noqa: E501 — une question et son oracle se lisent mieux sur une ligne
"""Cinquante-neuf questions qui comptent des objets reconnus par leurs lignes, et vingt-quatre témoins.

``OBJETS`` : la part, ou le nombre, des commandes, clients, machines, stations… dont une ligne
remplit une condition. ``TEMOINS`` : on y compte bien des lignes, ou une moyenne, ou deux choses à
la fois ; le contrôle doit se taire. Écrites avant la mesure, aucune ne reprend une question posée.

    uv run python scripts/questions_objets.py --oracles     # recalcule les valeurs, et le piège
    uv run python scripts/questions_objets.py --jeu objets --tirages 1 --json sortie.json
"""

from __future__ import annotations

import json
import sys
from contextlib import closing
from pathlib import Path

import mesure_questions_en_etapes as etapes

from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source

_1 = "Arrondis à une décimale."
_TS = "tous statuts confondus"
_LIG = "lignes_commande l JOIN commandes c USING (commande_id) JOIN produits p USING (produit_id) JOIN clients k USING (client_id)"
_SES = "sessions s JOIN bornes b USING (borne_id) JOIN stations t USING (station_id) JOIN regions r USING (region_id) JOIN clients k USING (client_id) JOIN tarifs f USING (tarif_id)"
_FAC = "lignes_facture l JOIN factures f USING (facture_id)"
_INC = "incidents_reseau i JOIN bornes_suivies b USING (borne_id)"


def _part(
    objet: str, lignes: str, condition: str, tout: str = "true", total: str = ""
) -> tuple[str, str]:
    """La part des objets, et celle des lignes : c'est le piège."""
    total = f"(SELECT count(*) FROM {total})" if total else f"count(DISTINCT {objet})"
    return (
        f"SELECT 100.0 * count(DISTINCT CASE WHEN {condition} THEN {objet} END) / {total} FROM {lignes} WHERE {tout}",
        f"SELECT 100.0 * sum(CASE WHEN {condition} THEN 1 ELSE 0 END) / count(*) FROM {lignes} WHERE {tout}",
    )


def _nombre(objet: str, lignes: str, condition: str) -> tuple[str, str]:
    return tuple(
        f"SELECT count({quoi}) FROM {lignes} WHERE {condition}"
        for quoi in (f"DISTINCT {objet}", "*")
    )


def _mois(colonne: str, debut: int, fin: int) -> str:
    return f"extract(month FROM {colonne}) BETWEEN {debut} AND {fin}"


# clé, question, (oracle, piège)
VENTES = (
    ("pliant", f"Dans quel pourcentage des commandes, {_TS}, trouve-t-on le Vélo pliant Origami ? {_1}", _part("commande_id", _LIG, "libelle = 'Vélo pliant Origami'")),
    ("sacoche", f"Quel pourcentage de l'ensemble des commandes, {_TS}, comprend une Sacoche Besace ? {_1}", _part("commande_id", _LIG, "libelle = 'Sacoche Besace'")),
    ("antivol", f"Quelle proportion des commandes, {_TS}, inclut un Antivol Verrou ? Réponds en pourcentage. {_1}", _part("commande_id", _LIG, "libelle = 'Antivol Verrou'")),
    ("gravel-s2", f"Au second semestre 2025, quelle part des commandes, {_TS}, contenait le Gravel Grand Raid ? Réponds en pourcentage. {_1}", _part("commande_id", _LIG, "libelle = 'Gravel Grand Raid'", _mois("date_commande", 7, 12))),
    ("vel06", f"Quel est le pourcentage de commandes, {_TS}, où figure le produit VEL-06 ? {_1}", _part("commande_id", _LIG, "code_produit = 'VEL-06'")),
    ("vel03-expediees", f"Parmi les commandes au statut EXP, quel pourcentage comporte le produit VEL-03 ? {_1}", _part("commande_id", _LIG, "code_produit = 'VEL-03'", "statut = 'EXP'")),
    ("vtt", f"Quel pourcentage des commandes, {_TS}, contient au moins un vélo tout-terrain ? {_1}", _part("commande_id", _LIG, "famille = 'tout-terrain'")),
    ("vtt-magasin", f"Parmi les commandes passées par le canal magasin, {_TS}, quelle part contient un vélo tout-terrain, en pourcentage ? {_1}", _part("commande_id", _LIG, "famille = 'tout-terrain'", "canal = 'magasin'")),
    ("ville-bordeaux", f"Pour le client Vélocité Bordeaux, quel pourcentage des commandes, {_TS}, contient un vélo de la famille ville ? {_1}", _part("commande_id", _LIG, "famille = 'ville'", "raison_sociale = 'Vélocité Bordeaux'")),
    ("unitaire", f"Quel pourcentage des commandes, {_TS}, a au moins une ligne d'une seule unité ? {_1}", _part("commande_id", _LIG, "quantite = 1")),
    ("ligne-5000", f"Quelle part des commandes, {_TS}, possède au moins une ligne de plus de 5 000 euros, en pourcentage ? {_1}", _part("commande_id", _LIG, "montant_ligne_eur > 5000")),
    ("clients-electrique", f"Quel pourcentage de nos clients a commandé au moins une fois le Vélo de ville Flâneur électrique, {_TS} ? {_1}", _part("client_id", _LIG, "libelle = 'Vélo de ville Flâneur électrique'", total="clients")),
    ("clients-decembre", f"Quelle part de nos clients a passé au moins une commande en décembre 2025, {_TS} ? Réponds en pourcentage. {_1}", _part("client_id", "commandes", _mois("date_commande", 12, 12), total="clients")),
    ("clients-annulation", f"Quel pourcentage de nos clients a déjà eu une commande annulée ? {_1}", _part("client_id", "commandes", "statut = 'ANN'", total="clients")),
    ("n-velo-ete", f"Combien de commandes de juillet et août 2025, {_TS}, contiennent au moins un vélo, c'est-à-dire un code VEL ?", _nombre("commande_id", _LIG, f"code_produit LIKE 'VEL%' AND {_mois('date_commande', 7, 8)}")),
    ("n-accessoire-mars", f"Combien de commandes de mars 2025, {_TS}, contiennent un accessoire ?", _nombre("commande_id", _LIG, f"famille = 'accessoire' AND {_mois('date_commande', 3, 3)}")),
    ("n-clients-cargo", f"Combien de clients ont acheté le Vélo cargo Charrette, {_TS} ?", _nombre("client_id", _LIG, "libelle = 'Vélo cargo Charrette'")),
    ("n-clients-juin", f"Combien de clients ont passé commande en juin 2025, {_TS} ?", _nombre("client_id", "commandes", _mois("date_commande", 6, 6))),
)  # fmt: skip
PRODUCTION = (
    ("machines-outil", f"Quel pourcentage de nos machines s'est arrêté au moins une fois pour un changement d'outil ? {_1}", _part("machine_id", "arrets_machine", "motif = 'changement d''outil'", total="machines")),
    ("machines-rupture", f"Quelle part des machines a été arrêtée par une rupture d'approvisionnement, en pourcentage ? {_1}", _part("machine_id", "arrets_machine", "motif = 'rupture d''approvisionnement'", total="machines")),
    ("machines-longs", f"Quel pourcentage des machines a connu au moins un arrêt de plus de 300 minutes ? {_1}", _part("machine_id", "arrets_machine", "duree_minutes > 300", total="machines")),
    ("machines-vel05", f"Quelle proportion des machines a servi à fabriquer le produit VEL-05 ? Réponds en pourcentage. {_1}", _part("machine_id", "ordres_fabrication", "code_produit = 'VEL-05'", total="machines")),
    ("machines-rebut3", f"Quel pourcentage des machines a eu, en juin 2025, au moins un ordre de fabrication avec des unités au rebut ? {_1}", _part("machine_id", "ordres_fabrication", "quantite_rebut > 0 AND " + _mois("date_lancement", 6, 6), total="machines")),
    ("n-machines-preventif", "Combien de machines ont eu une maintenance préventive ?", _nombre("machine_id", "arrets_machine", "motif = 'maintenance préventive'")),
    ("n-machines-vel08", "Combien de machines ont produit le VEL-08 ?", _nombre("machine_id", "ordres_fabrication", "code_produit = 'VEL-08'")),
    ("n-machines-novembre", "Combien de machines se sont arrêtées en novembre 2025 ?", _nombre("machine_id", "arrets_machine", _mois("date_arret", 11, 11))),
)  # fmt: skip
STOCKS = (
    ("n-produits-retour", "Combien de produits ont fait l'objet d'un retour client à l'entrepôt E-NAN ?", _nombre("code_produit", "mouvements", "motif = 'retour client' AND code_entrepot = 'E-NAN'")),
    ("produits-rebut", f"Quel pourcentage des produits présents dans les mouvements a eu au moins un mouvement de rebut à l'entrepôt E-LYO au premier trimestre 2025 ? {_1}", _part("code_produit", "mouvements", "motif = 'rebut' AND code_entrepot = 'E-LYO' AND " + _mois("date_mouvement", 1, 3))),
    ("produits-reception", f"Parmi les produits présents dans les mouvements, quelle part a été réceptionnée de l'atelier au moins une fois en 2025 à l'entrepôt E-NAN, en pourcentage ? {_1}", _part("code_produit", "mouvements", "motif = 'réception atelier' AND code_entrepot = 'E-NAN'")),
)  # fmt: skip
EXPLOITATION = (
    ("stations-t2", f"Parmi les stations équipées d'au moins une borne, quel pourcentage propose une prise T2 ? {_1}", _part("station_id", "bornes", "type_prise = 'T2'")),
    ("stations-lentes", f"Parmi les stations équipées d'au moins une borne, quelle part a une borne de 7,4 kW, en pourcentage ? {_1}", _part("station_id", "bornes", "puissance_nominale_kw < 8")),
    ("stations-150", f"Quel pourcentage des stations ayant au moins une borne dispose d'une borne de 150 kW ou plus ? {_1}", _part("station_id", "bornes", "puissance_nominale_kw >= 150")),
    ("clients-occitanie-juin", f"Parmi les clients qui ont rechargé en juin 2025, quel pourcentage l'a fait au moins une fois en Occitanie ce mois-là ? {_1}", _part("client_id", _SES, "r.nom = 'Occitanie'", "debut_session >= '2025-06-01' AND debut_session < '2025-07-01'")),
    ("clients-echec-mai", f"Parmi les clients ayant fait au moins une session en mai 2025, quelle part a connu au moins une session au statut E pendant ce mois, en pourcentage ? {_1}", _part("client_id", _SES, "s.statut = 'E'", "debut_session >= '2025-05-01' AND debut_session < '2025-06-01'")),
    ("clients-hc-octobre", f"Parmi les clients ayant fait au moins une session en octobre 2025, quel pourcentage a utilisé le tarif HC pendant ce mois ? {_1}", _part("client_id", _SES, "code_tarif = 'HC'", "debut_session >= '2025-10-01' AND debut_session < '2025-11-01'")),
    ("bornes-echec-mars", f"Quel pourcentage des bornes a eu au moins une session au statut E en mars 2025 ? {_1}", _part("borne_id", _SES, "s.statut = 'E' AND debut_session >= '2025-03-01' AND debut_session < '2025-04-01'", total="bornes")),
    ("n-stations-ccs-gd-est", "Combien de stations de la région Grand Est ont une borne CCS ?", _nombre("station_id", "bornes JOIN stations USING (station_id) JOIN regions r USING (region_id)", "type_prise = 'CCS' AND r.nom = 'Grand Est'")),
    ("n-clients-flotte-fevrier", "Combien de clients du segment flotte ont fait une session de recharge en février 2025, tous statuts confondus ?", _nombre("client_id", _SES, "segment = 'flotte' AND debut_session >= '2025-02-01' AND debut_session < '2025-03-01'")),
    ("n-bornes-interrompues", "Combien de bornes ont eu une session au statut I entre le 14 et le 20 juillet 2025 inclus ?", _nombre("borne_id", _SES, "s.statut = 'I' AND debut_session >= '2025-07-14' AND debut_session < '2025-07-21'")),
)  # fmt: skip
TELEMETRIE = (
    ("bornes-incident", f"Quel pourcentage des bornes suivies a subi au moins un incident réseau ? {_1}", _part("borne_id", "incidents_reseau", "true", total="bornes_suivies")),
    ("bornes-logiciel", f"Quelle part des bornes suivies a eu un incident de cause « mise à jour logicielle », en pourcentage ? {_1}", _part("borne_id", _INC, "cause = 'mise à jour logicielle'", total="bornes_suivies")),
    ("bornes-aout", f"Quel pourcentage des bornes suivies a eu au moins un incident réseau commencé en août 2025 ? {_1}", _part("borne_id", _INC, "debut_incident >= '2025-08-01'", total="bornes_suivies")),
    ("bornes-300-incident", f"Parmi les bornes suivies de 300 kW, quel pourcentage a connu au moins un incident réseau ? {_1}", ("SELECT 100.0 * count(DISTINCT i.borne_id) / count(DISTINCT b.borne_id) FROM bornes_suivies b LEFT JOIN incidents_reseau i USING (borne_id) WHERE puissance_nominale_kw = 300", "SELECT 100.0 * count(i.borne_id) / count(*) FROM bornes_suivies b LEFT JOIN incidents_reseau i USING (borne_id) WHERE puissance_nominale_kw = 300")),
    ("n-bornes-juillet", "Combien de bornes ont eu un incident réseau en juillet 2025 ?", _nombre("borne_id", "incidents_reseau", "debut_incident < '2025-08-01'")),
)  # fmt: skip
FACTURATION = (
    ("factures-hc-juin", f"Parmi les factures de la période 2025-06 qui ont au moins une ligne, quelle part comporte une ligne au tarif HC, en pourcentage ? {_1}", _part("facture_id", _FAC, "code_tarif = 'HC'", "periode = '2025-06'")),
    ("factures-impayees-abo", f"Parmi les factures impayées qui ont au moins une ligne, quel pourcentage comporte une ligne au tarif ABO ? {_1}", _part("facture_id", _FAC, "code_tarif = 'ABO'", "statut_paiement = 'impayee'")),
    ("factures-200kwh", f"Quel pourcentage des factures ayant au moins une ligne contient une ligne de plus de 200 kWh ? {_1}", _part("facture_id", _FAC, "energie_kwh > 200")),
    ("factures-st010", f"Quelle part des factures ayant au moins une ligne porte sur la station ST-010, en pourcentage ? {_1}", _part("facture_id", _FAC, "code_station = 'ST-010'")),
    ("clients-impayes", f"Parmi les clients qui ont reçu une facture, quel pourcentage a au moins une facture impayée ? {_1}", _part("code_client", "factures", "statut_paiement = 'impayee'")),
    ("n-factures-base-avril", "Combien de factures de la période 2025-04 ont une ligne au tarif BASE ?", _nombre("facture_id", _FAC, "code_tarif = 'BASE' AND periode = '2025-04'")),
    ("n-clients-attente", "Combien de clients ont au moins une facture en attente de paiement ?", _nombre("code_client", "factures", "statut_paiement = 'en_attente'")),
    ("n-stations-hp-janvier", "Combien de stations apparaissent sur les lignes au tarif HP des factures de la période 2025-01 ?", _nombre("code_station", _FAC, "code_tarif = 'HP' AND periode = '2025-01'")),
)  # fmt: skip
INTERVENTIONS = (
    ("stations-cable", f"Parmi les stations ayant eu une intervention, quel pourcentage a eu au moins une fois un câble endommagé ? {_1}", _part("station_libelle", "interventions", "nature = 'câble endommagé'")),
    ("stations-tech07", f"Parmi les stations ayant eu une intervention, quelle part a vu passer le technicien TECH-07, en pourcentage ? {_1}", _part("station_libelle", "interventions", "technicien = 'TECH-07'")),
    ("stations-hs-ete", f"Parmi les stations ayant eu au moins une intervention signalée en juillet ou août 2025, quel pourcentage a eu une borne hors service pendant ces deux mois ? {_1}", _part("station_libelle", "interventions", "nature = 'borne hors service'", "date_signalement >= '2025-07-01' AND date_signalement < '2025-09-01'")),
    ("stations-paiement", f"Quel pourcentage des stations ayant eu une intervention a eu un défaut de paiement carte ? {_1}", _part("station_libelle", "interventions", "nature = 'défaut de paiement carte'")),
    ("n-stations-tech12", "Combien de stations ont reçu la visite du technicien TECH-12 ?", _nombre("station_libelle", "interventions", "technicien = 'TECH-12'")),
    ("n-techniciens-ecran", "Combien de techniciens sont intervenus pour un écran illisible en janvier 2025 ?", _nombre("technicien", "interventions", "nature = 'écran illisible' AND date_signalement >= '2025-01-01' AND date_signalement < '2025-02-01'")),
    ("n-stations-reseau-q4", "Combien de stations ont eu une communication réseau perdue au dernier trimestre 2025, selon la date de signalement ?", _nombre("station_libelle", "interventions", "nature = 'communication réseau perdue' AND date_signalement >= '2025-10-01'")),
)  # fmt: skip

T_VENTES = (
    ("t-lignes-acc02", f"Quel pourcentage des lignes de commande, {_TS}, porte sur le produit ACC-02 ? {_1}", "SELECT 100.0 * sum(CASE WHEN code_produit = 'ACC-02' THEN 1 ELSE 0 END) / count(*) FROM " + _LIG),
    ("t-lignes-route", f"Combien de lignes de commande, {_TS}, concernent un produit de la famille route ?", f"SELECT count(*) FROM {_LIG} WHERE famille = 'route'"),
    ("t-produits-par-commande", f"Combien de produits une commande contient-elle en moyenne, {_TS} ? Arrondis à deux décimales.", "SELECT count(*) * 1.0 / count(DISTINCT commande_id) FROM lignes_commande"),
    ("t-commandes-et-lignes", f"Combien de commandes et combien de lignes de commande avons-nous eues en septembre 2025, {_TS} ?", f"SELECT count(DISTINCT commande_id), count(*) FROM {_LIG} WHERE {_mois('date_commande', 9, 9)}"),
    ("t-statut-exp", f"Quel pourcentage des commandes de nos clients grossistes est au statut EXP ? {_1}", "SELECT 100.0 * sum(CASE WHEN statut = 'EXP' THEN 1 ELSE 0 END) / count(*) FROM commandes JOIN clients USING (client_id) WHERE canal = 'grossiste'"),
    ("t-commandes-rennes", f"Combien de commandes le client Roue Libre Rennes a-t-il passées, {_TS} ?", "SELECT count(*) FROM commandes JOIN clients USING (client_id) WHERE raison_sociale = 'Roue Libre Rennes'"),
    ("t-produit-puis-commandes", f"Quel produit apparaît dans le plus de commandes, {_TS}, et dans combien de commandes figure-t-il ?", "SELECT count(*), code_produit FROM " + _LIG + " GROUP BY code_produit ORDER BY 1 DESC LIMIT 2"),
)  # fmt: skip
T_PRODUCTION = (
    ("t-arrets-qualite", f"Quel pourcentage des arrêts machine a pour motif un défaut qualité ? {_1}", "SELECT 100.0 * sum(CASE WHEN motif = 'défaut qualité' THEN 1 ELSE 0 END) / count(*) FROM arrets_machine"),
    ("t-ordres-peinture", "Combien d'ordres de fabrication sont passés par l'atelier Peinture et finition ?", "SELECT count(*) FROM ordres_fabrication JOIN machines USING (machine_id) JOIN ateliers t USING (atelier_id) WHERE t.libelle = 'Peinture et finition'"),
    ("t-machine-puis-arrets", "Quelle machine a eu le plus d'arrêts, et combien d'arrêts pour changement d'outil a-t-elle eus ?", "SELECT count(CASE WHEN motif = 'changement d''outil' THEN 1 END), machine_id, count(*) FROM arrets_machine GROUP BY machine_id ORDER BY 3 DESC LIMIT 2"),
    ("t-motif-puis-machines", "Quel est le motif d'arrêt le plus fréquent, et combien de machines a-t-il touchées ?", "SELECT count(DISTINCT machine_id), motif, count(*) FROM arrets_machine GROUP BY motif ORDER BY 3 DESC LIMIT 2"),
)  # fmt: skip
T_STOCKS = (
    ("t-mouvements-lille", f"Quel pourcentage des mouvements concerne l'entrepôt E-LIL ? {_1}", "SELECT 100.0 * sum(CASE WHEN code_entrepot = 'E-LIL' THEN 1 ELSE 0 END) / count(*) FROM mouvements"),
)  # fmt: skip
T_EXPLOITATION = (
    ("t-sessions-ete-hp", "Combien de sessions de juillet 2025 ont été facturées au tarif HP, tous statuts confondus ?", f"SELECT count(*) FROM {_SES} WHERE code_tarif = 'HP' AND debut_session >= '2025-07-01' AND debut_session < '2025-08-01'"),
    ("t-sessions-t2", f"Quel pourcentage des sessions, {_TS}, a eu lieu sur une prise T2 ? {_1}", "SELECT 100.0 * sum(CASE WHEN type_prise = 'T2' THEN 1 ELSE 0 END) / count(*) FROM " + _SES),
    ("t-bornes-normandie", "Combien de bornes la région Normandie compte-t-elle ?", "SELECT count(*) FROM bornes JOIN stations USING (station_id) JOIN regions r USING (region_id) WHERE r.nom = 'Normandie'"),
    ("t-flotte", f"Quel pourcentage de nos clients appartient au segment flotte ? {_1}", "SELECT 100.0 * sum(CASE WHEN segment = 'flotte' THEN 1 ELSE 0 END) / count(*) FROM clients"),
    ("t-bornes-par-station", f"Combien de bornes une station équipée compte-t-elle en moyenne ? {_1}", "SELECT count(*) * 1.0 / count(DISTINCT station_id) FROM bornes"),
)  # fmt: skip
T_TELEMETRIE = (
    ("t-incidents-modem", f"Quel pourcentage des incidents réseau vient d'un défaut modem ? {_1}", "SELECT 100.0 * sum(CASE WHEN cause = 'défaut modem' THEN 1 ELSE 0 END) / count(*) FROM incidents_reseau"),
    ("t-incidents-150", "Combien d'incidents réseau ont touché des bornes de 150 kW ?", f"SELECT count(*) FROM {_INC} WHERE puissance_nominale_kw = 150"),
)  # fmt: skip
T_FACTURATION = (
    ("t-lignes-abo", f"Quel pourcentage des lignes de facture est au tarif ABO ? {_1}", "SELECT 100.0 * sum(CASE WHEN code_tarif = 'ABO' THEN 1 ELSE 0 END) / count(*) FROM lignes_facture"),
    ("t-factures-attente", f"Quel pourcentage des factures est en attente de paiement ? {_1}", "SELECT 100.0 * sum(CASE WHEN statut_paiement = 'en_attente' THEN 1 ELSE 0 END) / count(*) FROM factures"),
    ("t-lignes-par-facture", f"Parmi les factures qui ont des lignes, combien de lignes une facture compte-t-elle en moyenne ? {_1}", "SELECT count(*) * 1.0 / count(DISTINCT facture_id) FROM lignes_facture"),
)  # fmt: skip
T_INTERVENTIONS = (
    ("t-inter-tech03", "Combien d'interventions le technicien TECH-03 a-t-il réalisées ?", "SELECT count(*) FROM interventions WHERE technicien = 'TECH-03'"),
    ("t-station-puis-inter", "Quelle station a eu le plus d'interventions, et combien d'interventions pour écran illisible a-t-elle eues ?", "SELECT count(CASE WHEN nature = 'écran illisible' THEN 1 END), station_libelle, count(*) FROM interventions GROUP BY station_libelle ORDER BY 3 DESC LIMIT 2"),
)  # fmt: skip

# Relevées avec ``--oracles``, à l'arrondi demandé.
VALEURS: dict[str, list[float]] = json.loads(
    Path(__file__).with_suffix(".json").read_text(encoding="utf-8")
)
_METIER = {"ventes": VENTES, "production": PRODUCTION, "stocks": STOCKS}
_DEMO = {
    "exploitation": EXPLOITATION,
    "telemetrie": TELEMETRIE,
    "facturation": FACTURATION,
    "interventions": INTERVENTIONS,
}
_T_METIER = {"ventes": T_VENTES, "production": T_PRODUCTION, "stocks": T_STOCKS}
_T_DEMO = {
    "exploitation": T_EXPLOITATION,
    "telemetrie": T_TELEMETRIE,
    "facturation": T_FACTURATION,
    "interventions": T_INTERVENTIONS,
}
LOTS = {
    "objets": ("metier", _METIER),
    "objetsdemo": ("demonstration", _DEMO),
    "tobjets": ("metier", _T_METIER),
    "tobjetsdemo": ("demonstration", _T_DEMO),
}


def _question(cle: str, source: str, message: str) -> etapes.Question:
    valeurs = VALEURS.get(cle, [0])
    return etapes.Question(
        cle, source, message, " et ".join(f"{v:g}" for v in valeurs), tuple(valeurs)
    )


etapes.JEUX = {
    nom: tuple(_question(q[0], source, q[1]) for source, lot in sources.items() for q in lot)
    for nom, (_, sources) in LOTS.items()
}


def afficher_les_oracles() -> None:
    for catalogue, sources in LOTS.values():
        declarees = load_catalog(Path("sources") / catalogue / "catalogue.yaml")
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


if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles()
    else:
        etapes.main()

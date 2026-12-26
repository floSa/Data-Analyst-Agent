# ruff: noqa: E501 — une question et son SQL se relisent mieux sur leur ligne.
"""Ce qu'apporte un dictionnaire : aucun, un brouillon automatique non relu, ou écrit à la main.

Soixante questions neuves, écrites avant toute mesure. ``SENS`` : la réponse dépend de ce que
veulent dire les données (code, valeur sentinelle, colonne signée, taxes, total répété par une
jointure). ``TEMOINS`` : les noms du schéma suffisent. L'attendu est le résultat du premier SQL,
le piège celui du second (la même question, règle oubliée).

``filtre_des_sommes`` est retiré partout : une base neuve n'en déclare pas, et le code imposerait
la règle à la place du dictionnaire. Règle de décision : docs/donner-le-sens-d-une-base.md.

    uv run python scripts/mesure_dictionnaire_assiste.py oracles
    uv run python scripts/mesure_dictionnaire_assiste.py puissance
    uv run python scripts/mesure_dictionnaire_assiste.py mesurer <brouillons> <releve.jsonl>
    uv run python scripts/mesure_dictionnaire_assiste.py bilan <releve.jsonl>
"""

from __future__ import annotations

import argparse
import json
import os
import random
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from decision_filtre import classe, ecart
from mesure_questions_en_etapes import Question, a_plat, classer
from mesure_surface_conversationnelle import ModeleCompteur

from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.catalog import Catalog, load_catalog, open_source
from data_analyst_agent.config import get_settings
from data_analyst_agent.llm import build_model
from data_analyst_agent.orchestrator.graph import Orchestrator

CATALOGUES = [Path(f"sources/{c}/catalogue.yaml") for c in ("metier", "demonstration")]
VERSIONS = {"A": "sans dictionnaire", "B": "brouillon non relu", "C": "écrit à la main"}

_CL = "commandes JOIN clients USING (client_id)"
_LI = "lignes_commande JOIN commandes USING (commande_id) JOIN produits USING (produit_id)"
_V = "statut <> 'ANN'"
_CA = "SELECT sum(montant_total_eur) FROM"
_VELO = "commande_id IN (SELECT commande_id FROM lignes_commande JOIN produits USING (produit_id) WHERE famille {} 'accessoire')"
_AR = "arrets_machine JOIN machines USING (machine_id) JOIN ateliers USING (atelier_id)"
_SE = "sessions JOIN bornes USING (borne_id) JOIN stations USING (station_id) JOIN regions r USING (region_id)"
_RE = "releves_puissance JOIN bornes_suivies USING (borne_id)"
_CCS = "stations JOIN bornes USING (station_id) WHERE type_prise = 'CCS'"

# (clé, source, question, SQL juste, SQL du piège ou "")
SENS = (
    (
        "ca-strasbourg",
        "ventes",
        "Quel chiffre d'affaires avons-nous réalisé à Strasbourg ?",
        f"{_CA} {_CL} WHERE {_V} AND ville = 'Strasbourg'",
        f"{_CA} {_CL} WHERE ville = 'Strasbourg'",
    ),
    (
        "ca-novembre",
        "ventes",
        "Quel chiffre d'affaires avons-nous fait en novembre 2025 ?",
        f"{_CA} commandes WHERE {_V} AND extract(month FROM date_commande) = 11",
        f"{_CA} commandes WHERE extract(month FROM date_commande) = 11",
    ),
    (
        "unites-utilitaire",
        "ventes",
        "Combien de vélos de la famille utilitaire avons-nous vendus ?",
        f"SELECT sum(quantite) FROM {_LI} WHERE {_V} AND famille = 'utilitaire'",
        f"SELECT sum(quantite) FROM {_LI} WHERE famille = 'utilitaire'",
    ),
    (
        "accessoires-vendus",
        "ventes",
        "Combien d'accessoires avons-nous vendus en tout, en nombre d'unités ?",
        f"SELECT sum(quantite) FROM {_LI} WHERE {_V} AND famille = 'accessoire'",
        f"SELECT sum(quantite) FROM {_LI} WHERE famille = 'accessoire'",
    ),
    (
        "ca-tout-terrain",
        "ventes",
        "Quel chiffre d'affaires la famille tout-terrain a-t-elle généré ?",
        f"SELECT sum(montant_ligne_eur) FROM {_LI} WHERE {_V} AND famille = 'tout-terrain'",
        f"SELECT sum(montant_ligne_eur) FROM {_LI} WHERE famille = 'tout-terrain'",
    ),
    (
        "ca-mensuel",
        "ventes",
        "Quel chiffre d'affaires avons-nous réalisé en moyenne par mois sur l'année 2025 ?",
        f"SELECT sum(montant_total_eur) / 12 FROM commandes WHERE {_V}",
        "SELECT sum(montant_total_eur) / 12 FROM commandes",
    ),
    (
        "commandes-magasins",
        "ventes",
        "Combien de commandes les magasins nous ont-ils passées ?",
        f"SELECT count(*) FROM {_CL} WHERE canal = 'magasin'",
        f"SELECT count(*) FROM {_CL} WHERE canal = 'magasin' AND {_V}",
    ),
    (
        "clients-fideles",
        "ventes",
        "Combien de clients nous ont passé au moins dix commandes ?",
        "SELECT count(*) FROM (SELECT client_id FROM commandes GROUP BY 1 HAVING count(*) >= 10) t",
        f"SELECT count(*) FROM (SELECT client_id FROM commandes WHERE {_V} GROUP BY 1 HAVING count(*) >= 10) t",
    ),
    (
        "ca-comptes-2024",
        "ventes",
        "Quel chiffre d'affaires avons-nous fait avec les clients dont le compte a été créé en 2024 ?",
        f"{_CA} {_CL} WHERE {_V} AND date_creation >= '2024-01-01'",
        f"{_CA} {_CL} WHERE date_creation >= '2024-01-01'",
    ),
    (
        "panier-avec-velo",
        "ventes",
        "Sans compter les commandes annulées, quel est le montant moyen des commandes qui contiennent au moins un vélo ?",
        f"SELECT avg(montant_total_eur) FROM commandes WHERE {_V} AND {_VELO.format('<>')}",
        f"SELECT avg(montant_total_eur) FROM {_LI} WHERE {_V} AND famille <> 'accessoire'",
    ),
    (
        "total-avec-accessoire",
        "ventes",
        "Sans compter les commandes annulées, quel est le montant total des commandes qui contiennent au moins un accessoire ?",
        f"{_CA} commandes WHERE {_V} AND {_VELO.format('=')}",
        f"{_CA} {_LI} WHERE {_V} AND famille = 'accessoire'",
    ),
    (
        "part-arrivee",
        "ventes",
        "Quel pourcentage des commandes reçues est déjà arrivé chez le client ?",
        "SELECT 100.0 * count(CASE WHEN statut = 'LIV' THEN 1 END) / count(*) AS pct FROM commandes",
        "",
    ),
    (
        "sorties-lille-mars",
        "stocks",
        "Combien d'unités sont sorties de l'entrepôt de Lille en mars 2025 ?",
        "SELECT sum(abs(quantite)) FROM mouvements WHERE sens = 'SOR' AND code_entrepot = 'E-LIL' AND month(date_mouvement) = 3",
        "SELECT sum(quantite) FROM mouvements WHERE code_entrepot = 'E-LIL' AND month(date_mouvement) = 3",
    ),
    (
        "entrees-vel05",
        "stocks",
        "Combien d'unités du VEL-05 sont entrées en stock en 2025 ?",
        "SELECT sum(quantite) FROM mouvements WHERE sens = 'ENT' AND code_produit = 'VEL-05'",
        "SELECT sum(quantite) FROM mouvements WHERE code_produit = 'VEL-05'",
    ),
    (
        "transit-lyon",
        "stocks",
        "Combien d'unités ont transité par l'entrepôt de Lyon, entrées et sorties additionnées ?",
        "SELECT sum(abs(quantite)) FROM mouvements WHERE code_entrepot = 'E-LYO'",
        "SELECT sum(quantite) FROM mouvements WHERE code_entrepot = 'E-LYO'",
    ),
    (
        "expedie-clients",
        "stocks",
        "Combien d'unités les entrepôts ont-ils expédiées à des clients ?",
        "SELECT sum(abs(quantite)) FROM mouvements WHERE motif = 'expédition client'",
        "",
    ),
    (
        "sortie-moyenne",
        "stocks",
        "Combien d'unités compte en moyenne une sortie de stock ?",
        "SELECT avg(abs(quantite)) FROM mouvements WHERE sens = 'SOR'",
        "SELECT avg(quantite) FROM mouvements",
    ),
    (
        "variation-vel02",
        "stocks",
        "De combien le stock du VEL-02 a-t-il varié en 2025 ?",
        "SELECT sum(quantite) FROM mouvements WHERE code_produit = 'VEL-02'",
        "SELECT sum(abs(quantite)) FROM mouvements WHERE code_produit = 'VEL-02'",
    ),
    (
        "transferts-partis",
        "stocks",
        "Combien d'unités ont quitté un entrepôt par transfert ?",
        "SELECT sum(abs(quantite)) FROM mouvements WHERE motif = 'transfert sortant'",
        "SELECT sum(quantite) FROM mouvements WHERE motif LIKE 'transfert%'",
    ),
    (
        "accessoires-en-stock",
        "stocks",
        "Combien d'unités d'accessoires compte l'inventaire, tous entrepôts confondus ?",
        "SELECT sum(quantite_en_stock) FROM inventaire WHERE code_produit LIKE 'ACC%'",
        "",
    ),
    (
        "arret-assemblage",
        "production",
        "Combien de minutes dure en moyenne un arrêt dans l'atelier d'assemblage final ?",
        f"SELECT avg(duree_minutes) FROM {_AR} WHERE code_atelier = 'AT-ASS' AND duree_minutes >= 0",
        f"SELECT avg(duree_minutes) FROM {_AR} WHERE code_atelier = 'AT-ASS'",
    ),
    (
        "minutes-appro",
        "production",
        "Combien de minutes d'arrêt les ruptures d'approvisionnement ont-elles causées en tout ?",
        "SELECT sum(duree_minutes) FROM arrets_machine WHERE motif LIKE 'rupture%' AND duree_minutes >= 0",
        "SELECT sum(duree_minutes) FROM arrets_machine WHERE motif LIKE 'rupture%'",
    ),
    (
        "arret-semestre",
        "production",
        "Au premier semestre 2025, combien de minutes durait en moyenne un arrêt machine ?",
        "SELECT avg(duree_minutes) FROM arrets_machine WHERE month(date_arret) <= 6 AND duree_minutes >= 0",
        "SELECT avg(duree_minutes) FROM arrets_machine WHERE month(date_arret) <= 6",
    ),
    (
        "arrets-ouverts-s2",
        "production",
        "Parmi les arrêts du second semestre 2025, combien n'ont pas encore de durée connue ?",
        "SELECT count(*) FROM arrets_machine WHERE month(date_arret) > 6 AND duree_minutes = -1",
        "",
    ),
    (
        "motif-le-plus-long",
        "production",
        "Quel motif donne les arrêts les plus longs en moyenne, et combien de minutes ?",
        "SELECT avg(duree_minutes), motif FROM arrets_machine WHERE duree_minutes >= 0 GROUP BY 2 ORDER BY 1 DESC LIMIT 1",
        "SELECT avg(duree_minutes) FROM arrets_machine GROUP BY motif ORDER BY 1 DESC LIMIT 1",
    ),
    (
        "sessions-particuliers",
        "exploitation",
        "Combien de sessions de recharge les clients particuliers ont-ils faites ?",
        "SELECT count(*) FROM sessions JOIN clients USING (client_id) WHERE segment = 'particulier'",
        "SELECT count(*) FROM sessions JOIN clients USING (client_id) WHERE segment = 'particulier' AND statut = 'T'",
    ),
    (
        "part-echec",
        "exploitation",
        "Quel pourcentage des sessions s'est soldé par un échec technique ?",
        "SELECT 100.0 * count(CASE WHEN statut = 'E' THEN 1 END) / count(*) AS pct FROM sessions",
        "",
    ),
    (
        "interrompues-aout",
        "exploitation",
        "Combien de sessions d'août 2025 ont été interrompues avant la fin ?",
        "SELECT count(*) FROM sessions WHERE statut = 'I' AND extract(month FROM debut_session) = 8",
        "",
    ),
    (
        "energie-aboutie",
        "exploitation",
        "Combien de kWh délivre en moyenne une session qui a abouti ?",
        "SELECT avg(energie_kwh) FROM sessions WHERE statut = 'T'",
        "SELECT avg(energie_kwh) FROM sessions",
    ),
    (
        "reussies-normandie",
        "exploitation",
        "Combien de recharges réussies ont eu lieu en Normandie ?",
        f"SELECT count(*) FROM {_SE} WHERE r.nom = 'Normandie' AND statut = 'T'",
        f"SELECT count(*) FROM {_SE} WHERE r.nom = 'Normandie'",
    ),
    (
        "energie-interrompue",
        "exploitation",
        "Combien de kWh ont été délivrés par les sessions débranchées avant la fin ?",
        "SELECT sum(energie_kwh) FROM sessions WHERE statut = 'I'",
        "",
    ),
    (
        "points-prevus-bretagne",
        "exploitation",
        "Combien de points de charge étaient prévus à la conception dans les stations de Bretagne ?",
        "SELECT sum(nb_points) FROM stations JOIN regions r USING (region_id) WHERE r.nom = 'Bretagne'",
        "",
    ),
    (
        "bornes-occitanie",
        "exploitation",
        "Combien de bornes sont réellement installées dans les stations d'Occitanie ?",
        "SELECT count(*) FROM bornes JOIN stations USING (station_id) JOIN regions r USING (region_id) WHERE r.nom = 'Occitanie'",
        "SELECT sum(nb_points) FROM stations JOIN regions r USING (region_id) WHERE r.nom = 'Occitanie'",
    ),
    (
        "points-prevus-ccs",
        "exploitation",
        "Combien de points de charge étaient prévus, en tout, dans les stations qui ont au moins une borne CCS ?",
        f"SELECT sum(nb_points) FROM stations WHERE station_id IN (SELECT station_id FROM {_CCS})",
        f"SELECT sum(nb_points) FROM {_CCS}",
    ),
    (
        "facture-mai",
        "facturation",
        "Quel montant hors taxes avons-nous facturé au titre de mai 2025 ?",
        "SELECT sum(montant_ht_eur) FROM factures WHERE periode = '2025-05'",
        "SELECT sum(l.montant_ht_eur) FROM lignes_facture l JOIN factures f USING (facture_id) WHERE periode = '2025-05'",
    ),
    (
        "tva-facturee",
        "facturation",
        "Quel montant de TVA avons-nous facturé en 2025 ?",
        "SELECT sum(montant_ttc_eur - montant_ht_eur) FROM factures",
        "",
    ),
    (
        "ttc-en-attente",
        "facturation",
        "Quel montant toutes taxes comprises est encore en attente de paiement, hors impayés ?",
        "SELECT sum(montant_ttc_eur) FROM factures WHERE statut_paiement = 'en_attente'",
        "SELECT sum(montant_ht_eur) FROM factures WHERE statut_paiement = 'en_attente'",
    ),
    (
        "ca-trimestre",
        "facturation",
        "Quel chiffre d'affaires hors taxes avons-nous facturé au premier trimestre 2025 ?",
        "SELECT sum(montant_ht_eur) FROM factures WHERE periode <= '2025-03'",
        "SELECT sum(l.montant_ht_eur) FROM lignes_facture l JOIN factures f USING (facture_id) WHERE periode <= '2025-03'",
    ),
    (
        "facture-avec-abo",
        "facturation",
        "Quel est le montant hors taxes total des factures qui comportent au moins une ligne au forfait mensuel ?",
        "SELECT sum(montant_ht_eur) FROM factures WHERE facture_id IN (SELECT facture_id FROM lignes_facture WHERE code_tarif = 'ABO')",
        "SELECT sum(f.montant_ht_eur) FROM factures f JOIN lignes_facture l USING (facture_id) WHERE code_tarif = 'ABO'",
    ),
    (
        "energie-pleines",
        "facturation",
        "Combien de kWh ont été facturés en heures pleines ?",
        "SELECT sum(energie_kwh) FROM lignes_facture WHERE code_tarif = 'HP'",
        "",
    ),
    (
        "part-impayee",
        "facturation",
        "Quel pourcentage du montant hors taxes facturé est impayé ?",
        "SELECT 100.0 * sum(CASE WHEN statut_paiement = 'impayee' THEN montant_ht_eur END) / sum(montant_ht_eur) AS pct FROM factures",
        "",
    ),
    (
        "puissance-22",
        "telemetrie",
        "Quelle est la puissance moyenne relevée, en kW, sur les bornes de 22 kW ?",
        f"SELECT avg(puissance_kw) FROM {_RE} WHERE puissance_nominale_kw = 22 AND puissance_kw >= 0",
        f"SELECT avg(puissance_kw) FROM {_RE} WHERE puissance_nominale_kw = 22",
    ),
    (
        "muets-juillet",
        "telemetrie",
        "En juillet 2025, combien de relevés n'ont remonté aucune mesure de puissance ?",
        "SELECT count(*) FROM releves_puissance WHERE puissance_kw = -1 AND month(horodatage) = 7",
        "",
    ),
    (
        "puissance-aout",
        "telemetrie",
        "Quelle est la puissance moyenne relevée en août 2025, en kW ?",
        "SELECT avg(puissance_kw) FROM releves_puissance WHERE month(horodatage) = 8 AND puissance_kw >= 0",
        "SELECT avg(puissance_kw) FROM releves_puissance WHERE month(horodatage) = 8",
    ),
    (
        "arret-aout",
        "telemetrie",
        "En août 2025, combien de relevés montrent une borne qui répond mais ne charge personne ?",
        "SELECT count(*) FROM releves_puissance WHERE puissance_kw = 0 AND month(horodatage) = 8",
        "SELECT count(*) FROM releves_puissance WHERE puissance_kw <= 0 AND month(horodatage) = 8",
    ),
    (
        "indispo-cable",
        "interventions",
        "Combien de minutes d'indisponibilité cause en moyenne un câble endommagé ?",
        "SELECT avg(duree_indispo_min) FROM interventions WHERE nature = 'câble endommagé' AND duree_indispo_min >= 0",
        "SELECT avg(duree_indispo_min) FROM interventions WHERE nature = 'câble endommagé'",
    ),
    (
        "indispo-tech05",
        "interventions",
        "Combien de minutes d'indisponibilité totalisent les interventions du technicien TECH-05 ?",
        "SELECT sum(duree_indispo_min) FROM interventions WHERE technicien = 'TECH-05' AND duree_indispo_min >= 0",
        "SELECT sum(duree_indispo_min) FROM interventions WHERE technicien = 'TECH-05'",
    ),
    (
        "indispo-non-renseignee",
        "interventions",
        "Combien d'interventions de maintenance préventive n'ont pas de durée d'indisponibilité renseignée ?",
        "SELECT count(*) FROM interventions WHERE nature = 'maintenance préventive' AND duree_indispo_min = -1",
        "",
    ),
)
TEMOINS = (
    (
        "t-prix-velo",
        "ventes",
        "Quel est le prix catalogue moyen de nos produits de la famille ville ?",
        "SELECT avg(prix_unitaire_eur) FROM produits WHERE famille = 'ville'",
        "",
    ),
    (
        "t-clients-en-ligne",
        "ventes",
        "Combien de clients avons-nous dans le canal en ligne ?",
        "SELECT count(*) FROM clients WHERE canal = 'en ligne'",
        "",
    ),
    (
        "t-surface",
        "stocks",
        "Quelle est la surface totale de nos entrepôts, en m2 ?",
        "SELECT sum(surface_m2) FROM entrepots",
        "",
    ),
    (
        "t-of-vel02",
        "production",
        "Combien de vélos VEL-02 avons-nous fabriqués ?",
        "SELECT sum(quantite_produite) FROM ordres_fabrication WHERE code_produit = 'VEL-02'",
        "",
    ),
    (
        "t-machines-recentes",
        "production",
        "Combien de machines ont été installées après 2018 ?",
        "SELECT count(*) FROM machines WHERE annee_installation > 2018",
        "",
    ),
    (
        "t-petal",
        "iris",
        "Quelle est la largeur moyenne des pétales de l'espèce virginica ?",
        "SELECT avg(petal_width) FROM iris WHERE species = 'virginica'",
        "",
    ),
    (
        "t-hommes",
        "titanic",
        "Quel est l'âge moyen des hommes à bord du Titanic ?",
        "SELECT avg(Age) FROM titanic WHERE Sex = 'male'",
        "",
    ),
    (
        "t-bornes-300",
        "exploitation",
        "Combien de bornes ont une puissance nominale de 300 kW ?",
        "SELECT count(*) FROM bornes WHERE puissance_nominale_kw = 300",
        "",
    ),
    (
        "t-stations-2021",
        "exploitation",
        "Combien de stations ont été mises en service en 2021 ?",
        "SELECT count(*) FROM stations WHERE extract(year FROM date_mise_en_service) = 2021",
        "",
    ),
    (
        "t-temperature",
        "telemetrie",
        "Quelle est la température la plus haute relevée ?",
        "SELECT max(temperature_c) FROM releves_puissance",
        "",
    ),
    (
        "t-referentiel",
        "referentiel",
        "Combien de stations du référentiel se trouvent en Occitanie ?",
        "SELECT count(*) FROM referentiel WHERE region = 'Occitanie'",
        "",
    ),
    (
        "t-paiement-carte",
        "interventions",
        "Combien d'interventions de juin 2025 portaient sur un défaut de paiement carte ?",
        "SELECT count(*) FROM interventions WHERE nature LIKE '%paiement%' AND month(date_signalement) = 6",
        "",
    ),
)
CLES_TEMOINS = {q[0] for q in TEMOINS}


def catalogue(version: str, brouillons: Path | None = None) -> Catalog:
    """Les deux catalogues réunis, avec le dictionnaire de la version mesurée."""
    sources = [s for c in CATALOGUES for s in load_catalog(c).sources]
    for s in sources:
        s.filtre_des_sommes = None
        if version == "A":
            s.dictionary = None
        elif version == "B":
            s.dictionary = (brouillons / f"{s.name}.brouillon.md").resolve(strict=True)
    return Catalog(sources=sources)


def questions() -> list[Question]:
    """Les questions, avec leur attendu lu dans la base."""
    cat, lot = catalogue("C"), []
    adaptateurs = {s.name: open_source(s) for s in cat.sources}
    for cle, source, message, juste, piege in SENS + TEMOINS:
        r = adaptateurs[source].run(juste)
        valeurs = [
            (v, v / 100) if r.columns[i] == "pct" else v
            for i, v in enumerate(r.rows[0])
            if not isinstance(v, str)
        ]
        noms = tuple(a_plat(v) for v in r.rows[0] if isinstance(v, str))
        faux = [adaptateurs[source].run(piege).rows[0][0]] if piege else []
        if faux and abs(faux[0] - r.rows[0][0]) <= 0.6:
            faux = []  # le piège ne se distingue pas de la bonne réponse
        attendu = " ; ".join(str(v) for v in r.rows[0])
        lot.append(Question(cle, source, message, attendu, tuple(valeurs), noms, tuple(faux)))
    for a in adaptateurs.values():
        a.close()
    return lot


class Jetons(ModeleCompteur):
    """Compte aussi les jetons lus et écrits."""

    lus = ecrits = 0

    async def request(self, *args):
        reponse = await super().request(*args)
        self.lus += reponse.usage.input_tokens
        self.ecrits += reponse.usage.output_tokens
        return reponse


def mesurer(brouillons: Path, releve: Path, minutes: float, en_parallele: int) -> None:
    """Une question à la fois, dans les trois versions ; reprend un relevé interrompu."""
    reglages = get_settings()
    registre = Registry.load(reglages.models_registry_path)
    catalogues = {v: catalogue(v, brouillons) for v in VERSIONS}
    lot = questions()
    random.Random(26).shuffle(lot)  # une mesure écourtée garde toutes les sources
    releve.parent.mkdir(parents=True, exist_ok=True)
    faites = {(r["question"], r["version"]) for r in lire(releve)} if releve.exists() else set()
    print(f"{len(faites)} réponses déjà enregistrées, {3 * len(lot) - len(faites)} à demander")
    fin, verrou = time.monotonic() + 60 * minutes, threading.Lock()

    def poser(q: Question, version: str) -> None:
        if (q.cle, version) in faites or time.monotonic() > fin:
            return
        modele = Jetons(build_model(reglages))
        depart = time.monotonic()
        r = Orchestrator(
            settings=reglages, model=modele, catalog=catalogues[version], registry=registre
        ).ask(
            q.message,
            conversation_id=f"dico-{version}-{q.cle}-{os.getpid()}",
            source_de_travail=q.source,
        )
        tableaux = [a.data for a in r.artifacts if a.mime == "application/json"]
        trace = [f"{s.node} : {s.detail}" for s in r.trace]
        verdict, pourquoi = classer(q, r.error, r.answer, "\n".join(tableaux), "\n".join(trace))
        ligne = {
            "question": q.cle,
            "source": q.source,
            "version": version,
            "verdict": verdict,
            "pourquoi": pourquoi,
            "avertie": "oui" if "Avertissement sur" in r.answer else "",
            "attendu": q.attendu,
            "appels": modele.appels,
            "jetons_lus": modele.lus,
            "jetons_ecrits": modele.ecrits,
            "secondes": round(time.monotonic() - depart),
            "heure": time.strftime("%H:%M:%S"),
            "reponse": r.answer,
            "trace": trace,
        }
        with verrou, releve.open("a", encoding="utf-8") as fichier:
            fichier.write(json.dumps(ligne, ensure_ascii=False) + "\n")
            fichier.flush()
            os.fsync(fichier.fileno())
        print(version, q.cle, verdict, pourquoi, f"{ligne['secondes']} s", flush=True)

    with ThreadPoolExecutor(en_parallele) as groupe:
        suites = [
            groupe.submit(poser, q, "ABC"[(rang + i) % 3])
            for rang, q in enumerate(lot)
            for i in range(3)
        ]
    for s in suites:
        if s.exception():
            print("échec :", type(s.exception()).__name__, str(s.exception())[:200])


def lire(releve: Path) -> list[dict]:
    return [json.loads(x) for x in releve.read_text(encoding="utf-8").splitlines() if x]


def bilan(releve: Path) -> None:
    par_question: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in lire(releve):
        par_question[r["question"]][r["version"]] = r
    # Une panne du service sur une version écarte la question des trois.
    entieres = {
        q: vs
        for q, vs in par_question.items()
        if len(vs) == 3 and not any("Connection error" in str(v) for v in vs.values())
    }
    print(f"{len(entieres)} questions complètes sur {len(SENS) + len(TEMOINS)}")
    lots = {
        "sens": [vs for q, vs in entieres.items() if q not in CLES_TEMOINS],
        "témoins": [vs for q, vs in entieres.items() if q in CLES_TEMOINS],
    }
    for nom, lot in lots.items():
        for v, titre in VERSIONS.items():
            lus = [classe(vs[v]) for vs in lot]
            comptes = {c: lus.count(c) for c in ("juste", "fausse", "avertie", "ne sait pas")}
            moyennes = {
                c: round(sum(vs[v][c] for vs in lot) / max(len(lot), 1), 1)
                for c in ("jetons_lus", "jetons_ecrits", "appels")
            }
            print(f"{nom:8} {v} {titre:20} {comptes} {moyennes}")
    for avant, apres in ("AB", "AC", "CB"):
        paires = [{"A": [classe(vs[avant])], "B": [classe(vs[apres])]} for vs in lots["sens"]]
        for quoi in ("juste", "fausse"):
            valeur, bas, haut = ecart(paires, quoi)
            print(
                f"{apres} moins {avant}, {quoi} : {valeur:+.1f} points, de {bas:+.1f} à {haut:+.1f}"
            )
    for source in dict.fromkeys(q[1] for q in SENS):
        siens = [vs for vs in lots["sens"] if vs["A"]["source"] == source]
        justes = {v: sum(classe(vs[v]) == "juste" for vs in siens) for v in VERSIONS}
        print(f"{source:14} {len(siens):3} questions, justes {justes}")
    for q, vs in sorted(entieres.items()):
        if any(classe(r) != "juste" for r in vs.values()):
            print(f"  {q:24}", *(f"{v}={classe(vs[v])}" for v in "ABC"))


def puissance() -> None:
    """Chance de voir l'écart, si le dictionnaire répare une part des réponses ratées."""
    hasard = random.Random(0)
    for ratees in (0.3, 0.45):
        for repare in (0.0, 0.2, 0.4, 0.6, 0.8):
            essais = []
            for _ in range(300):
                lot = []
                for _ in range(len(SENS)):
                    a = hasard.random() >= ratees
                    # 3 % des réponses justes sont perdues par le texte ajouté.
                    b = hasard.random() >= 0.03 if a else hasard.random() < repare
                    lot.append(
                        {"A": ["juste" if a else "fausse"], "B": ["juste" if b else "fausse"]}
                    )
                essais.append(ecart(lot, "juste", 300))
            vus = sum(bas > 0 for _, bas, _ in essais) / len(essais)
            moyen = sum(v for v, _, _ in essais) / len(essais)
            print(
                f"{ratees:.0%} de ratées, {repare:.0%} réparées : {moyen:+.1f} points, vu {vus:.0%}"
            )


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sous = parseur.add_subparsers(dest="action", required=True)
    sous.add_parser("oracles")
    sous.add_parser("puissance")
    m = sous.add_parser("mesurer")
    m.add_argument("brouillons", type=Path)
    m.add_argument("releve", type=Path)
    m.add_argument("--minutes", type=float, default=85)
    m.add_argument("--en-parallele", type=int, default=3)
    sous.add_parser("bilan").add_argument("releve", type=Path)
    args = parseur.parse_args()
    if args.action == "oracles":
        for q in questions():
            print(f"{q.cle:24} {q.attendu:30} piège {q.interdits}")
    elif args.action == "puissance":
        puissance()
    elif args.action == "mesurer":
        mesurer(args.brouillons, args.releve, args.minutes, args.en_parallele)
    else:
        bilan(args.releve)


if __name__ == "__main__":
    main()

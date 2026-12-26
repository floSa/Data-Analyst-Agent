# ruff: noqa: E501 — une question et son SQL se relisent mieux sur leur ligne.
"""Quarante-huit questions de durée ou d'écart entre deux dates, et leurs témoins.

Écrites avant toute mesure du conseil sur les durées (``aide_sur_les_durees``). Moitié Postgres,
moitié DuckDB. Chaque question dit ce qui serait ambigu : le sort des commandes annulées, ce
qu'on compte (la différence entre deux dates, sans ajouter un jour) et l'arrondi. Onze demandent
un découpage par client, machine, produit ou région ; quand le chiffre obtenu sans lui a un sens,
il est dans ``interdits``.

Les témoins viennent de ``questions_inedites.py`` : une question simple sur deux, dans l'ordre
du fichier, en sautant celles qui portent sur une durée.

    uv run python scripts/questions_durees.py --oracles
    DAA_CATALOG_PATH=sources/metier/catalogue.yaml \\
      uv run python scripts/questions_durees.py --jeu durees --tirages 1
"""

from __future__ import annotations

import re
import sys

from mesure_questions_en_etapes import JEUX, main
from questions_inedites import SIMPLES, SIMPLES_DEMO, _q, afficher_les_oracles

_TOUTES = "commandes annulées comprises"
_DIFF = "Compte la différence entre les deux dates, sans ajouter de jour."
_UNE = "Arrondis à une décimale."


def _suite(table: str, date: str, groupe: str = "", filtre: str = "true", ecart: str = "") -> str:
    """Les écarts, en jours, entre lignes successives (de même ``groupe``)."""
    decoupe = f"PARTITION BY {groupe} " if groupe else ""
    return (
        f"(SELECT *, {date}::date - lag({date}::date) OVER ({decoupe}ORDER BY {date}) AS jours "
        f"FROM {table} WHERE {filtre}) AS suite"
    )


_COMMANDES = "commandes JOIN clients USING (client_id)"
_C = "raison_sociale"


def _client(nom: str) -> str:
    return f"raison_sociale = '{nom}'"


VENTES = (
    (
        "max-braquet",
        f"Quel est le plus long écart, en jours, entre deux commandes successives de Grand Braquet SA, {_TOUTES} ?",
        f"SELECT max(jours) FROM {_suite(_COMMANDES, 'date_commande', '', _client('Grand Braquet SA'))}",
    ),
    (
        "etendue-passion",
        f"Combien de jours séparent la première et la dernière commande de Vélo Passion Tours, {_TOUTES} ? {_DIFF}",
        f"SELECT max(date_commande) - min(date_commande) FROM {_COMMANDES} WHERE {_client('Vélo Passion Tours')}",
    ),
    (
        "compte-premiere",
        f"En moyenne sur nos clients, combien de jours s'écoulent entre la création du compte et la première commande, {_TOUTES} ? {_UNE}",
        f"SELECT avg(p - date_creation) FROM (SELECT date_creation, min(date_commande) p FROM {_COMMANDES} GROUP BY client_id, date_creation) t",
    ),
    (
        "client-max",
        f"Quel client a laissé passer le plus grand nombre de jours entre deux de ses commandes successives, {_TOUTES}, et combien de jours ?",
        f"SELECT jours, {_C} FROM {_suite(_COMMANDES, 'date_commande', 'client_id')} WHERE jours IS NOT NULL ORDER BY 1 DESC LIMIT 2",
    ),
    (
        "client-rythme",
        f"Quel client a le plus petit nombre moyen de jours entre deux de ses commandes successives, {_TOUTES}, et quelle est cette moyenne ? {_UNE}",
        f"SELECT avg(jours), {_C} FROM {_suite(_COMMANDES, 'date_commande', 'client_id')} GROUP BY 2 ORDER BY 1 LIMIT 2",
    ),
    (
        "moyenne-meme-client",
        f"Tous clients confondus, combien de jours s'écoulent en moyenne entre deux commandes successives d'un même client, {_TOUTES} ? {_UNE}",
        f"SELECT avg(jours) FROM {_suite('commandes', 'date_commande', 'client_id')}",
        f"SELECT avg(jours) FROM {_suite('commandes', 'date_commande')}",
    ),
    (
        "silence-rennes",
        f"Au 31 décembre 2025, combien de jours s'étaient écoulés depuis la dernière commande de Roue Libre Rennes, {_TOUTES} ? {_DIFF}",
        f"SELECT DATE '2025-12-31' - max(date_commande) FROM {_COMMANDES} WHERE {_client('Roue Libre Rennes')}",
    ),
    (
        "clients-silencieux",
        f"Combien de clients n'avaient rien commandé depuis plus de 60 jours au 31 décembre 2025, {_TOUTES} ?",
        "SELECT count(*) FROM (SELECT client_id FROM commandes GROUP BY 1 HAVING DATE '2025-12-31' - max(date_commande) > 60) t",
    ),
    (
        "anciennete",
        f"Quelle était l'ancienneté moyenne des comptes de nos clients au 31 décembre 2025, en jours depuis leur création ? {_UNE}",
        "SELECT avg(DATE '2025-12-31' - date_creation) FROM clients",
    ),
    (
        "etendue-annulees",
        f"Combien de jours séparent la première et la dernière des commandes annulées ? {_DIFF}",
        "SELECT max(date_commande) - min(date_commande) FROM commandes WHERE statut = 'ANN'",
    ),
    (
        "commandes-rapprochees",
        f"Combien de commandes ont été passées 7 jours au plus après la commande précédente du même client, {_TOUTES} ?",
        f"SELECT count(*) FROM {_suite('commandes', 'date_commande', 'client_id')} WHERE jours <= 7",
        f"SELECT count(*) FROM {_suite('commandes', 'date_commande')} WHERE jours <= 7",
    ),
    (
        "grossistes",
        f"Chez les grossistes, combien de jours s'écoulent en moyenne entre deux commandes successives d'un même client, {_TOUTES} ? {_UNE}",
        "SELECT avg(jours) FROM "
        + _suite(_COMMANDES, "date_commande", "client_id", "canal = 'grossiste'"),
        "SELECT avg(jours) FROM " + _suite(_COMMANDES, "date_commande", "", "canal = 'grossiste'"),
    ),
    (
        "rayon-hors-annulees",
        f"Sans compter les commandes annulées, combien de jours s'écoulent en moyenne entre deux commandes successives d'Atelier du Rayon ? {_UNE}",
        "SELECT avg(jours) FROM "
        + _suite(
            _COMMANDES, "date_commande", "", _client("Atelier du Rayon") + " AND statut <> 'ANN'"
        ),
    ),
    (
        "pedalier-hors-annulees",
        "Sans compter les commandes annulées, quel est le plus long écart, en jours, entre deux commandes successives de pedalier-online.fr ?",
        "SELECT max(jours) FROM "
        + _suite(
            _COMMANDES, "date_commande", "", _client("pedalier-online.fr") + " AND statut <> 'ANN'"
        ),
    ),
)
_MINUTES = "extract(epoch FROM fin_session - debut_session) / 60"
EXPLOITATION = (
    (
        "session-moyenne",
        f"Combien de minutes dure en moyenne une session de recharge, tous statuts confondus ? {_UNE}",
        f"SELECT avg({_MINUTES}) FROM sessions",
    ),
    (
        "session-max",
        "Combien de minutes a duré la plus longue session de recharge, tous statuts confondus ?",
        f"SELECT max({_MINUTES}) FROM sessions",
    ),
    (
        "sessions-longues",
        "Combien de sessions de recharge ont duré plus de 90 minutes, tous statuts confondus ?",
        f"SELECT count(*) FROM sessions WHERE {_MINUTES} > 90",
    ),
    (
        "session-chademo",
        f"Combien de minutes dure en moyenne une session sur une borne à prise CHAdeMO, tous statuts confondus ? {_UNE}",
        f"SELECT avg({_MINUTES}) FROM sessions JOIN bornes USING (borne_id) WHERE type_prise = 'CHAdeMO'",
    ),
    (
        "etendue-stations",
        f"Combien de jours séparent la mise en service de la plus ancienne station et celle de la plus récente ? {_DIFF}",
        "SELECT max(date_mise_en_service) - min(date_mise_en_service) FROM stations",
    ),
    (
        "rythme-stations",
        f"Combien de jours s'écoulent en moyenne entre deux mises en service successives de stations, dans l'ordre des dates ? {_UNE}",
        f"SELECT avg(jours) FROM {_suite('stations', 'date_mise_en_service')}",
    ),
    (
        "age-stations",
        f"Au 31 décembre 2025, depuis combien de jours nos stations étaient-elles en service, en moyenne ? {_UNE}",
        "SELECT avg(DATE '2025-12-31' - date_mise_en_service) FROM stations",
    ),
    (
        "plus-long-trou-stations",
        "Quel est le plus long écart, en jours, entre deux mises en service successives de stations ?",
        f"SELECT max(jours) FROM {_suite('stations', 'date_mise_en_service')}",
    ),
    (
        "region-trou",
        "Dans quelle région s'est-il écoulé le plus de jours entre deux mises en service successives de stations de cette même région, et combien de jours ?",
        f"SELECT jours, nom_region FROM {_suite('(SELECT date_mise_en_service, r.nom nom_region FROM stations JOIN regions r USING (region_id)) s', 'date_mise_en_service', 'nom_region')} WHERE jours IS NOT NULL ORDER BY 1 DESC LIMIT 2",
    ),
    (
        "anciennete-abonnes",
        f"Au 31 décembre 2025, combien de jours s'étaient écoulés en moyenne depuis l'inscription de nos clients particuliers ? {_UNE}",
        "SELECT avg(DATE '2025-12-31' - date_inscription) FROM clients WHERE segment = 'particulier'",
    ),
)
_ARRETS = "arrets_machine JOIN machines USING (machine_id)"
PRODUCTION = (
    (
        "max-m007",
        "Quel est le plus long écart, en jours, entre deux arrêts successifs de la machine M-007 ?",
        "SELECT max(jours) FROM " + _suite(_ARRETS, "date_arret", "", "code_machine = 'M-007'"),
    ),
    (
        "rythme-vel03",
        f"Combien de jours s'écoulent en moyenne entre deux lancements successifs d'ordres de fabrication du VEL-03 ? {_UNE}",
        "SELECT avg(jours) FROM "
        + _suite("ordres_fabrication", "date_lancement", "", "code_produit = 'VEL-03'"),
    ),
    (
        "moyenne-meme-machine",
        f"Toutes machines confondues, combien de jours s'écoulent en moyenne entre deux arrêts successifs d'une même machine ? {_UNE}",
        f"SELECT avg(jours) FROM {_suite('arrets_machine', 'date_arret', 'machine_id')}",
        f"SELECT avg(jours) FROM {_suite('arrets_machine', 'date_arret')}",
    ),
    (
        "machine-max",
        "Quelle machine est restée le plus de jours entre deux de ses arrêts successifs, et combien de jours ? Donne son code.",
        f"SELECT jours, code_machine FROM {_suite(_ARRETS, 'date_arret', 'code_machine')} WHERE jours IS NOT NULL ORDER BY 1 DESC LIMIT 2",
    ),
    (
        "etendue-vel06",
        f"Combien de jours séparent le premier et le dernier lancement d'un ordre de fabrication du VEL-06 ? {_DIFF}",
        "SELECT max(date_lancement) - min(date_lancement) FROM ordres_fabrication WHERE code_produit = 'VEL-06'",
    ),
    (
        "silence-m006",
        f"Au 31 décembre 2025, combien de jours s'étaient écoulés depuis le dernier arrêt de la machine M-006 ? {_DIFF}",
        f"SELECT DATE '2025-12-31' - max(date_arret) FROM {_ARRETS} WHERE code_machine = 'M-006'",
    ),
    (
        "lancements-rapproches",
        "Combien d'ordres de fabrication ont été lancés 5 jours au plus après l'ordre précédent du même produit ?",
        f"SELECT count(*) FROM {_suite('ordres_fabrication', 'date_lancement', 'code_produit')} WHERE jours <= 5",
        f"SELECT count(*) FROM {_suite('ordres_fabrication', 'date_lancement')} WHERE jours <= 5",
    ),
    (
        "produit-rythme",
        f"Quel produit a le plus petit nombre moyen de jours entre deux lancements successifs, et quelle est cette moyenne ? {_UNE}",
        f"SELECT avg(jours), code_produit FROM {_suite('ordres_fabrication', 'date_lancement', 'code_produit')} GROUP BY 2 ORDER BY 1 LIMIT 2",
    ),
)
STOCKS = (
    (
        "max-lille",
        "Quel est le plus long écart, en jours, entre deux mouvements successifs du produit ACC-02 à l'entrepôt E-LIL ?",
        "SELECT max(jours) FROM "
        + _suite(
            "mouvements",
            "date_mouvement",
            "",
            "code_produit = 'ACC-02' AND code_entrepot = 'E-LIL'",
        ),
    ),
    (
        "rythme-vel07",
        f"Combien de jours s'écoulent en moyenne entre deux mouvements successifs du produit VEL-07, tous entrepôts confondus ? {_UNE}",
        "SELECT avg(jours) FROM "
        + _suite("mouvements", "date_mouvement", "", "code_produit = 'VEL-07'"),
    ),
    (
        "produit-immobile",
        "Quel produit est resté le plus de jours entre deux de ses mouvements successifs, tous entrepôts confondus, et combien de jours ? Donne son code.",
        f"SELECT jours, code_produit FROM {_suite('mouvements', 'date_mouvement', 'code_produit')} WHERE jours IS NOT NULL ORDER BY 1 DESC LIMIT 2",
    ),
    (
        "silence-acc04",
        f"Au 31 décembre 2025, combien de jours s'étaient écoulés depuis la dernière entrée en stock du produit ACC-04 ? {_DIFF}",
        "SELECT DATE '2025-12-31' - max(date_mouvement)::date FROM mouvements WHERE code_produit = 'ACC-04' AND sens = 'ENT'",
    ),
    (
        "etendue-lyon",
        f"Combien de jours séparent le premier et le dernier mouvement de l'entrepôt E-LYO ? {_DIFF}",
        "SELECT max(date_mouvement)::date - min(date_mouvement)::date FROM mouvements WHERE code_entrepot = 'E-LYO'",
    ),
)
_DELAI = "date_resolution - date_signalement"
INTERVENTIONS = (
    (
        "resolution-moyenne",
        f"Combien de jours s'écoulent en moyenne entre le signalement et la résolution d'une intervention ? {_UNE}",
        f"SELECT avg({_DELAI}) FROM interventions",
    ),
    (
        "resolution-ecran",
        f"Pour les écrans illisibles, combien de jours s'écoulent en moyenne entre le signalement et la résolution ? {_UNE}",
        f"SELECT avg({_DELAI}) FROM interventions WHERE nature = 'écran illisible'",
    ),
    (
        "resolution-max",
        "Quel est le plus grand nombre de jours entre le signalement et la résolution d'une intervention ?",
        f"SELECT max({_DELAI}) FROM interventions",
    ),
    (
        "technicien-rapide",
        f"Quel technicien a le plus petit nombre moyen de jours entre signalement et résolution, et quelle est cette moyenne ? {_UNE}",
        f"SELECT avg({_DELAI}), technicien FROM interventions GROUP BY 2 ORDER BY 1 LIMIT 2",
    ),
    (
        "resolutions-lentes",
        "Combien d'interventions ont été résolues plus de 15 jours après leur signalement ?",
        f"SELECT count(*) FROM interventions WHERE {_DELAI} > 15",
    ),
    (
        "technicien-7",
        f"Combien de jours s'écoulent en moyenne entre deux signalements successifs confiés au technicien TECH-07 ? {_UNE}",
        "SELECT avg(jours) FROM "
        + _suite("interventions", "date_signalement", "", "technicien = 'TECH-07'"),
    ),
)
_M = "date_diff('second', debut_incident, fin_incident) / 60"
TELEMETRIE = (
    (
        "incident-moyen",
        f"Combien de minutes dure en moyenne un incident réseau ? {_UNE}",
        f"SELECT avg({_M}) FROM incidents_reseau",
    ),
    (
        "incident-cause",
        f"Quelle cause d'incident réseau donne la durée moyenne la plus longue, et combien de minutes ? {_UNE}",
        f"SELECT avg({_M}), cause FROM incidents_reseau GROUP BY 2 ORDER BY 1 DESC LIMIT 2",
    ),
    (
        "incidents-longs",
        "Combien d'incidents réseau ont duré plus de 6 heures ?",
        f"SELECT count(*) FROM incidents_reseau WHERE {_M} > 360",
    ),
    (
        "incident-max",
        "Combien de minutes a duré le plus long incident réseau ?",
        f"SELECT max({_M}) FROM incidents_reseau",
    ),
)
REFERENTIEL = (
    (
        "bretagne",
        f"Combien de jours séparent la première et la dernière mise en service d'une station de Bretagne, stations démontées comprises ? {_DIFF}",
        "SELECT max(date_mise_en_service) - min(date_mise_en_service) FROM referentiel WHERE region = 'Bretagne'",
    ),
)

# Dix questions en heures ou en minutes, écrites après le conseil qui ne parlait que de jours.
_DEUX = "Arrondis à deux décimales."
MINUTES_EXPLOITATION = (
    (
        "heures-mars",
        f"Combien d'heures durent au total les sessions de recharge commencées en mars 2025, tous statuts confondus ? {_UNE}",
        f"SELECT sum({_MINUTES}) / 60 FROM sessions WHERE debut_session >= '2025-03-01' AND debut_session < '2025-04-01'",
    ),
    (
        "heures-interrompues",
        f"Combien d'heures dure en moyenne une session de recharge interrompue ? {_DEUX}",
        f"SELECT avg({_MINUTES}) / 60 FROM sessions WHERE statut = 'I'",
    ),
    (
        "minutes-particuliers",
        f"Combien de minutes dure en moyenne une session d'un client particulier, tous statuts confondus ? {_UNE}",
        f"SELECT avg({_MINUTES}) FROM sessions JOIN clients USING (client_id) WHERE segment = 'particulier'",
    ),
    (
        "minutes-courte",
        "Combien de minutes a duré la plus courte session de recharge, tous statuts confondus ?",
        f"SELECT min({_MINUTES}) FROM sessions",
    ),
    (
        "heures-entre-sessions",
        f"À la station Colmar — Stade, combien d'heures s'écoulent en moyenne entre les débuts de deux sessions successives, tous statuts confondus ? {_DEUX}",
        "SELECT extract(epoch FROM max(debut_session) - min(debut_session)) / 3600 / (count(*) - 1) FROM sessions JOIN bornes USING (borne_id) JOIN stations USING (station_id) WHERE nom = 'Colmar — Stade'",
    ),
)
# Six de plus, écrites après la correction qui ne montre que l'unité demandée.
_SUIVANTES = "sessions JOIN bornes USING (borne_id) JOIN stations USING (station_id) WHERE nom = "
_ECART_MOYEN = (
    "SELECT extract(epoch FROM max(debut_session) - min(debut_session)) / {} / (count(*) - 1) FROM "
)
MINUTES_EXPLOITATION += (
    (
        "heures-rouen",
        f"À la station Rouen — Université, combien d'heures s'écoulent en moyenne entre les débuts de deux sessions successives, tous statuts confondus ? {_DEUX}",
        _ECART_MOYEN.format(3600) + _SUIVANTES + "'Rouen — Université'",
    ),
    (
        "minutes-cherbourg",
        f"À la station Cherbourg — Centre, combien de minutes s'écoulent en moyenne entre les débuts de deux sessions successives, tous statuts confondus ? {_UNE}",
        _ECART_MOYEN.format(60) + _SUIVANTES + "'Cherbourg — Centre'",
    ),
    (
        "heures-client",
        f"Combien d'heures le client CLI-0001 a-t-il passées en charge au total, tous statuts confondus ? {_DEUX}",
        f"SELECT sum({_MINUTES}) / 60 FROM sessions JOIN clients USING (client_id) WHERE code_client = 'CLI-0001'",
    ),
    (
        "heures-t2",
        f"Combien d'heures dure en moyenne une session sur une prise T2, tous statuts confondus ? {_DEUX}",
        f"SELECT avg({_MINUTES}) / 60 FROM sessions JOIN bornes USING (borne_id) WHERE type_prise = 'T2'",
    ),
)
MINUTES_TELEMETRIE = (
    (
        "heures-surchauffe",
        f"Combien d'heures dure en moyenne un incident réseau causé par une surchauffe ? {_DEUX}",
        f"SELECT avg({_M}) / 60 FROM incidents_reseau WHERE cause = 'surchauffe'",
    ),
    (
        "heures-secteur",
        f"Combien d'heures durent au total les incidents réseau causés par une coupure secteur ? {_UNE}",
        f"SELECT sum({_M}) / 60 FROM incidents_reseau WHERE cause = 'coupure secteur'",
    ),
    (
        "incidents-courts",
        "Combien d'incidents réseau ont duré moins de 2 heures ?",
        f"SELECT count(*) FROM incidents_reseau WHERE {_M} < 120",
    ),
    (
        "minutes-modem",
        f"Combien de minutes dure en moyenne un incident réseau causé par un défaut modem ? {_UNE}",
        f"SELECT avg({_M}) FROM incidents_reseau WHERE cause = 'défaut modem'",
    ),
    (
        "heures-entre-incidents",
        f"Combien d'heures s'écoulent en moyenne entre les débuts de deux incidents réseau successifs, toutes bornes confondues ? {_DEUX}",
        "SELECT date_diff('second', min(debut_incident), max(debut_incident)) / 3600 / (count(*) - 1) FROM incidents_reseau",
    ),
)
MINUTES_TELEMETRIE += (
    (
        "heures-logicielle",
        f"Combien d'heures durent au total les incidents réseau causés par une mise à jour logicielle ? {_UNE}",
        f"SELECT sum({_M}) / 60 FROM incidents_reseau WHERE cause = 'mise à jour logicielle'",
    ),
    (
        "heures-juillet",
        f"Combien d'heures dure en moyenne un incident réseau commencé avant le 16 juillet 2025 ? {_DEUX}",
        f"SELECT avg({_M}) / 60 FROM incidents_reseau WHERE debut_incident < '2025-07-16'",
    ),
)

# Relevés avec ``--oracles`` : la valeur, le nom exigé, et la valeur obtenue sans découpage.
ATTENDUS: dict[str, tuple[float | None, str, float | None]] = {
    "max-braquet": (91, "", None),
    "etendue-passion": (281, "", None),
    "compte-premiere": (655.28, "", None),
    "client-max": (148, "distri-cycles", None),
    "client-rythme": (13.82, "atelier du rayon", None),
    "moyenne-meme-client": (31.25, "", None),  # sans découpage : 2,03, qu'un simple « 2 » imitait
    "silence-rennes": (140, "", None),
    "clients-silencieux": (5, "", None),
    "anciennete": (978.17, "", None),
    "etendue-annulees": (251, "", None),
    "commandes-rapprochees": (44, "", 175),
    "grossistes": (35.81, "", 10.06),
    "rayon-hors-annulees": (14.64, "", None),
    "pedalier-hors-annulees": (74, "", None),
    "session-moyenne": (121.15, "", None),
    "session-max": (240.0, "", None),
    "sessions-longues": (30185, "", None),
    "session-chademo": (121.58, "", None),
    "etendue-stations": (1991, "", None),
    "rythme-stations": (16.73, "", None),
    "age-stations": (1539.29, "", None),
    "plus-long-trou-stations": (57, "", None),
    "region-trou": (660, "pays de la loire", None),
    "anciennete-abonnes": (1040.07, "", None),
    "max-m007": (60, "", None),
    "rythme-vel03": (23.07, "", None),
    "moyenne-meme-machine": (36.77, "", 5.25),
    "machine-max": (239, "m-002", None),
    "etendue-vel06": (320, "", None),
    "silence-m006": (119, "", None),
    "lancements-rapproches": (22, "", 122),
    "produit-rythme": (15.09, "vel-01", None),
    "max-lille": (114, "", None),
    "rythme-vel07": (7.53, "", None),
    "produit-immobile": (61, "acc-01", None),
    "silence-acc04": (11, "", None),
    "etendue-lyon": (362, "", None),
    "resolution-moyenne": (10.61, "", None),
    "resolution-ecran": (10.56, "", None),
    "resolution-max": (21, "", None),
    "technicien-rapide": (8.95, "tech-09", None),
    "resolutions-lentes": (260, "", None),
    "technicien-7": (5.97, "", None),
    "incident-moyen": (290.27, "", None),
    "incident-cause": (311.68, "surchauffe", None),
    "incidents-longs": (93, "", None),
    "incident-max": (None, r"\b597\b|\b9 ?h(eures?)?,?( et)? ?57\b", None),  # 9 h 57 min
    "bretagne": (1976, "", None),
    "heures-rouen": (17.92, "", None),
    "minutes-cherbourg": (516.64, "", None),
    "heures-client": (103.75, "", None),
    "heures-t2": (2.01, "", None),
    "heures-logicielle": (314.73, "", None),
    "heures-juillet": (4.5, "", None),
    "heures-mars": (8117.23, "", None),
    "heures-interrompues": (2.07, "", None),
    "minutes-particuliers": (120.7, "", None),
    "minutes-courte": (1, "", None),
    "heures-entre-sessions": (11.47, "", None),
    "heures-surchauffe": (5.19, "", None),
    "heures-secteur": (258.12, "", None),
    "incidents-courts": (49, "", None),
    "minutes-modem": (261.79, "", None),
    "heures-entre-incidents": (6.0, "", None),
}


def _lot(**sources):
    lot = []
    for source, questions in sources.items():
        for cle, message, sql, *_ in questions:
            valeur, nom, piege = ATTENDUS[cle]
            attendu = f"{nom} {'' if valeur is None else valeur}".strip()
            exiges = () if valeur is None else (valeur,)
            motifs = (nom,) if nom else ()
            interdits = () if piege is None else (piege,)
            lot.append(_q(cle, source, message, attendu, exiges, motifs, interdits, sql=sql))
    return tuple(lot)


def _temoins(lot):
    sans_duree = [(q, sql) for q, sql in lot if not re.search("dur[ée]|jours|temps", q.message)]
    return tuple(sans_duree[::2])


DUREES = _lot(ventes=VENTES, production=PRODUCTION, stocks=STOCKS)
DUREES_DEMO = _lot(
    exploitation=EXPLOITATION,
    interventions=INTERVENTIONS,
    telemetrie=TELEMETRIE,
    referentiel=REFERENTIEL,
)
MINUTES_DEMO = _lot(exploitation=MINUTES_EXPLOITATION, telemetrie=MINUTES_TELEMETRIE)
LOTS = {
    "durees": ("metier", DUREES),
    "durees-demo": ("demonstration", DUREES_DEMO),
    "minutes-demo": ("demonstration", MINUTES_DEMO),
    "temoins-durees": ("metier", _temoins(SIMPLES)),
    "temoins-durees-demo": ("demonstration", _temoins(SIMPLES_DEMO)),
}
JEUX.update({nom: tuple(q for q, _ in lot) for nom, (_, lot) in LOTS.items()})

if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles(LOTS)
    else:
        main()

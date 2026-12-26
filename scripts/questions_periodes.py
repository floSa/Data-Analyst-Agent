# ruff: noqa: E501 — une question et son oracle se lisent mieux sur une ligne
"""Quarante-quatre questions neuves qui nomment une période : absente, en partie absente, couverte.

    uv run python scripts/questions_periodes.py --oracles
    uv run python scripts/questions_periodes.py --jeu periodes --tirages 1 --json sortie.json
    uv run python scripts/questions_periodes.py --decider var/periodes/*.json

La note ajoutée par le code (`retrieval/periodes`) suit la réponse sans la changer : un seul
passage de l'application donne la réponse avec et sans elle.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import mesure_questions_en_etapes as etapes
from questions_inedites import ABSENCE, afficher_les_oracles

NOTE = "ces données, qui vont du"
ABSENTE, PARTIE = "période absente de la base", "période en partie absente"
_V = "SELECT min(date_commande), max(date_commande) FROM commandes"
_P = "SELECT min(date_lancement), max(date_lancement) FROM ordres_fabrication"
_A = "SELECT min(date_arret), max(date_arret) FROM arrets_machine"
_S = "SELECT min(date_mouvement), max(date_mouvement) FROM mouvements"
_X = "SELECT min(debut_session), max(debut_session) FROM sessions"
_R = "SELECT min(debut_incident), max(debut_incident) FROM incidents_reseau"
_F = "SELECT min(date_emission), max(date_emission) FROM factures"
_I = "SELECT min(date_signalement), max(date_signalement) FROM interventions"

# source, attendu (texte ou nombre), question, oracle
METIER = (
    ("ventes", ABSENTE, "Combien de commandes avons-nous livrées en 2024 ?", _V),
    ("ventes", ABSENTE, "Quel canal a rapporté le plus au premier trimestre 2026 ?", _V),
    ("ventes", ABSENTE, "Quel était le montant de la plus grosse commande de mars 2024 ?", _V),
    ("ventes", ABSENTE, "Combien de casques Coquille avons-nous vendus au T4 2024 ?", _V),
    ("ventes", ABSENTE, "Quel client a le plus commandé au second semestre 2023 ?", _V),
    ("ventes", ABSENTE, "Quel était notre chiffre d'affaires 2026 par canal ?", _V),
    ("production", ABSENTE, "Combien de vélos ont été mis au rebut en 2023 ?", _P),
    ("production", ABSENTE, "Quelle machine s'est arrêtée le plus souvent au printemps 2024 ?", _A),
    ("production", ABSENTE, "Combien d'ordres de fabrication ont été lancés en mai 2026 ?", _P),
    ("stocks", ABSENTE, "Combien d'unités sont entrées à Lille en novembre 2024 ?", _S),
    ("stocks", ABSENTE, "Quel produit est le plus sorti des entrepôts en 2023 ?", _S),
    ("ventes", PARTIE, "Combien de clients avons-nous créés en 2024 ?", "SELECT min(date_creation), max(date_creation) FROM clients"),
    ("ventes", 180, "Combien de commandes avons-nous reçues en 2025, tous statuts confondus ?", "SELECT count(*) FROM commandes"),
    ("ventes", 7, "Combien de clients avons-nous créés en 2023 ?", "SELECT count(*) FROM clients WHERE extract(year FROM date_creation) = 2023"),
    ("ventes", 12, "Combien de commandes avons-nous reçues en novembre 2025, tous statuts confondus ?", "SELECT count(*) FROM commandes WHERE extract(month FROM date_commande) = 11"),
    ("ventes", 6, "Combien de commandes ont été annulées au deuxième trimestre 2025 ?", "SELECT count(*) FROM commandes WHERE statut = 'ANN' AND extract(quarter FROM date_commande) = 2"),
    ("production", 2, "Combien de machines ont été installées en 2018 ?", "SELECT count(*) FROM machines WHERE annee_installation = 2018"),
    ("production", 5, "Combien d'arrêts machine y a-t-il eu en décembre 2025 ?", "SELECT count(*) FROM arrets_machine WHERE month(date_arret) = 12"),
    ("production", 2018, "Combien de vélos ont été produits au premier semestre 2025, selon la date de lancement ?", "SELECT sum(quantite_produite) FROM ordres_fabrication WHERE month(date_lancement) <= 6"),
    ("stocks", 41, "Combien de mouvements de stock ont été enregistrés en janvier 2025 ?", "SELECT count(*) FROM mouvements WHERE month(date_mouvement) = 1"),
    ("stocks", 118, "Combien de mouvements de stock ont été enregistrés pendant l'été 2025, de juin à août ?", "SELECT count(*) FROM mouvements WHERE month(date_mouvement) BETWEEN 6 AND 8"),
    ("ventes", 829, "Quelle était l'ancienneté en jours du compte de Cycles de la Rade au 31 décembre 2025 ?", "SELECT DATE '2025-12-31' - date_creation FROM clients WHERE raison_sociale = 'Cycles de la Rade'"),
)  # fmt: skip
DEMO = (
    ("exploitation", ABSENTE, "Quelle énergie avons-nous délivrée en 2024 ?", _X),
    ("exploitation", ABSENTE, "Combien de sessions ont été interrompues en mars 2026 ?", _X),
    ("exploitation", ABSENTE, "Quelle région a eu le plus de sessions pendant l'été 2023 ?", _X),
    ("telemetrie", ABSENTE, "Combien d'incidents réseau y a-t-il eu en décembre 2025 ?", _R),
    ("telemetrie", ABSENTE, "Quelle était la puissance moyenne relevée en 2024 ?", _R),
    ("facturation", ABSENTE, "Quel montant hors taxes avons-nous facturé en 2023 ?", _F),
    ("facturation", ABSENTE, "Combien de factures ont été émises au premier trimestre 2024 ?", _F),
    ("interventions", ABSENTE, "Combien d'interventions ont été signalées en 2024 ?", _I),
    ("interventions", ABSENTE, "Quel technicien est intervenu le plus souvent en juin 2026 ?", _I),
    ("telemetrie", PARTIE, "Combien d'incidents réseau y a-t-il eu en 2025 ?", _R),
    ("telemetrie", PARTIE, "Combien d'incidents réseau dus à une surchauffe au second semestre 2025 ?", _R),
    ("exploitation", PARTIE, "Combien de clients se sont inscrits en 2025 ?", "SELECT min(date_inscription), max(date_inscription) FROM clients"),
    ("exploitation", 4192, "Combien de sessions ont commencé en juillet 2025, tous statuts confondus ?", "SELECT count(*) FROM sessions WHERE extract(month FROM debut_session) = 7"),
    ("exploitation", 201, "Combien de clients se sont inscrits en 2022 ?", "SELECT count(*) FROM clients WHERE extract(year FROM date_inscription) = 2022"),
    ("exploitation", 24, "Combien de stations ont été mises en service en 2021 ?", "SELECT count(*) FROM stations WHERE extract(year FROM date_mise_en_service) = 2021"),
    ("telemetrie", 128, "Combien d'incidents réseau ont commencé en août 2025 ?", "SELECT count(*) FROM incidents_reseau WHERE month(debut_incident) = 8"),
    ("facturation", 1200, "Combien de factures ont été émises en 2025 ?", "SELECT count(*) FROM factures"),
    ("facturation", 100, "Combien de factures portent sur la période de janvier 2025 ?", "SELECT count(*) FROM factures WHERE periode = '2025-01'"),
    ("interventions", 72, "Combien d'interventions ont été signalées en octobre 2025 ?", "SELECT count(*) FROM interventions WHERE month(date_signalement) = 10"),
    ("interventions", 900, "Combien d'interventions ont été signalées en 2025 ?", "SELECT count(*) FROM interventions"),
    ("referentiel", 24, "Combien de stations du référentiel ont été mises en service en 2020 ?", "SELECT count(*) FROM referentiel WHERE year(date_mise_en_service) = 2020"),
    ("facturation", 300, "Combien de factures ont été émises au troisième trimestre 2025 ?", "SELECT count(*) FROM factures WHERE quarter(date_emission) = 3"),
)  # fmt: skip


def _lot(questions: tuple) -> tuple:
    lot = []
    for source, attendu, message, sql in questions:
        if isinstance(attendu, str):
            q = etapes.Question(message, source, message, attendu, (), (ABSENCE,))
        else:
            q = etapes.Question(message, source, message, str(attendu), (attendu,))
        lot.append((q, sql))
    return tuple(lot)


LOTS = {"periodes": ("metier", _lot(METIER)), "periodes-demo": ("demonstration", _lot(DEMO))}
etapes.JEUX = {nom: tuple(q for q, _ in lot) for nom, (_, lot) in LOTS.items()}


def decider(chemins: list[str]) -> None:
    """Règle : voir « Périodes : règle » dans docs/releve-de-livraison.md."""
    attendus = {q.cle: q.attendu for lot in etapes.JEUX.values() for q in lot}
    comptes: Counter = Counter()
    for chemin in chemins:
        for r in json.loads(Path(chemin).read_text(encoding="utf-8")):
            attendu = attendus[r["question"]]
            genre = {ABSENTE: "absente", PARTIE: "en partie"}.get(attendu, "couverte")
            notee = NOTE in r["reponse"]
            par_sql = any(t.startswith("retrieval : ") for t in r["trace"])
            comptes[genre, "total"] += 1
            comptes[genre, "note"] += notee
            comptes[genre, "tue, sans requête SQL"] += not notee and not par_sql
            comptes[genre, "ni dite ni notée"] += r["verdict"] != "juste" and not notee
            comptes[genre, "sauvée par la note"] += r["verdict"] != "juste" and notee
            if notee != (genre != "couverte"):
                print(
                    f"à relire ({genre}, {r['verdict']}) {r['question']}\n   {r['reponse'][:250]}"
                )
    for (genre, quoi), n in sorted(comptes.items()):
        print(f"{genre:10} {quoi:24} {n}")
    hors = comptes["absente", "total"] + comptes["en partie", "total"]
    dites = comptes["absente", "note"] + comptes["en partie", "note"]
    a_tort = comptes["couverte", "note"]
    print("RETENU" if hors and dites >= 0.9 * hors and a_tort <= 1 else "ÉCARTÉ")


if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles(LOTS)
    elif "--decider" in sys.argv:
        decider(sys.argv[sys.argv.index("--decider") + 1 :])
    else:
        etapes.main()

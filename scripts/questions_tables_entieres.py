"""Dix questions neuves : sept croisements qui lisent une grosse table, trois témoins.

Écrites, avec la règle, le 28 décembre 2026, après la correction et avant toute mesure avec un
modèle. Valeurs attendues et valeurs coupées calculées sans modèle, sur les données de démonstration
entières puis coupées à 10 000 lignes (`tests/integration/test_croisement_demonstration.py`).

RÈGLE. Petit modèle du service, deux passages, version qui prévient (A, branche `table-coupee`)
contre version qui calcule sur tout (B, branche `tables-entieres`), mêmes sources, trois questions
de front au plus. « Touchée par la coupe » = annoncée partielle, ou trompeuse. La correction est
retenue si :

1. au moins trois des sept croisements sont touchés par la coupe au moins une fois avec A — sinon
   « non démontré », quel que soit le reste ;
2. sur les quatorze réponses aux croisements, B en a au moins quatre justes de plus que A ;
3. aucune des vingt réponses de B n'est touchée par la coupe ;
4. aucun témoin juste avec A n'est manqué avec B au même passage.

Une réponse fausse de B sans coupe est une erreur de SQL du modèle : elle est comptée, elle ne met
pas en cause la correction. Les durées sont données, elles ne décident de rien.

    bash scripts/mesurer_table_coupee.sh table-coupee questions_tables_entieres
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from statistics import median

from mesure_questions_en_etapes import Question
from questions_table_coupee import etat, mesurer

CROISEMENTS = (
    Question(
        "sessions-impayes",
        "exploitation",
        "Combien de sessions de recharge, tous statuts confondus, ont été faites par des clients "
        "qui ont au moins une facture impayée ?",
        "11 278 (table coupée : 2 408)",
        (11_278,),
    ),
    Question(
        "energie-tech04",
        "exploitation",
        "Quelle énergie totale, en kWh, a été délivrée dans les stations où le technicien TECH-04 "
        "est intervenu au moins une fois pour un câble endommagé ?",
        "109 042,03 kWh (table coupée : 23 220,83)",
        (109_042.03,),
    ),
    Question(
        "muets-chademo",
        "telemetrie",
        "Combien de relevés de puissance muets viennent de bornes à prise CHAdeMO ?",
        "5 643 (table coupée : 38)",
        (5643,),
    ),
    Question(
        "erreurs-secteur",
        "exploitation",
        "Combien de sessions en erreur ont eu lieu sur les bornes qui ont connu au moins une "
        "coupure secteur dans les incidents réseau ?",
        "194 (table coupée : 35)",
        (194,),
    ),
    Question(
        "maximum-poitiers",
        "telemetrie",
        "Quelle est la plus forte puissance, en kW, relevée par la télémétrie sur les bornes de la "
        "station Poitiers — Hôpital ? Donne deux décimales.",
        "149,93 kW (table coupée : aucun relevé de cette station)",
        (149.93,),
    ),
    Question(
        "duree-modem",
        "exploitation",
        "Combien de minutes dure en moyenne une session, tous statuts confondus, sur les bornes "
        "qui ont connu au moins un défaut modem ? Arrondis à deux décimales.",
        "119,94 min (table coupée : 121,55)",
        (119.94,),
    ),
    Question(
        "chaud-occitanie",
        "telemetrie",
        "Combien de relevés dépassent 40 degrés dans l'armoire, pour les bornes des stations "
        "d'Occitanie ?",
        "70 (table coupée : 2)",
        (70,),
    ),
)
TEMOINS = (
    Question(
        "impayees-flotte",
        "facturation",
        "Combien de factures impayées concernent des clients du segment flotte ?",
        "32 (deux sources, mais aucune grosse table à lire)",
        (32,),
    ),
    Question(
        "interventions-bretagne",
        "interventions",
        "Combien d'interventions portent sur des stations que le référentiel place en Bretagne ?",
        "140 (deux petites sources)",
        (140,),
    ),
    Question(
        "energie-mars",
        "exploitation",
        "Quelle énergie totale, en kWh, a été délivrée par les sessions commencées en mars 2025 ?",
        "148 737,63 kWh (une seule source, rien n'est coupé)",
        (148_737.63,),
    ),
)
QUESTIONS = CROISEMENTS + TEMOINS


def touchee(verdict: str) -> bool:
    return verdict == "trompeuse" or "partiel" in verdict


def decider(dossier: Path) -> None:
    releves = {
        (v, p): json.loads((dossier / f"{v}-{p}.json").read_text(encoding="utf-8"))
        for v in "AB"
        for p in (1, 2)
    }
    lus = {cas: {r["cle"]: etat(r) for r in rs} for cas, rs in releves.items()}
    print("| question | A1 | A2 | B1 | B2 |\n|---|---|---|---|---|")
    for q in QUESTIONS:
        print(f"| `{q.cle}` | " + " | ".join(lus[v, p][q.cle] for v in "AB" for p in (1, 2)) + " |")

    demontrees = sum(any(touchee(lus["A", p][q.cle]) for p in (1, 2)) for q in CROISEMENTS)
    a, b = (
        sum(lus[v, p][q.cle].startswith("juste") for q in CROISEMENTS for p in (1, 2)) for v in "AB"
    )
    touchees = sum(touchee(e) for p in (1, 2) for e in lus["B", p].values())
    perdus = sum(
        lus["A", p][q.cle].startswith("juste") and not lus["B", p][q.cle].startswith("juste")
        for q in TEMOINS
        for p in (1, 2)
    )
    durees = [median(r["secondes"] for p in (1, 2) for r in releves[v, p]) for v in "AB"]
    print(f"\nTouchés par la coupe avec A : {demontrees} croisement(s) sur 7 (il en faut 3)")
    print(f"Croisements justes : A {a}, B {b} sur 14 (il faut 4 de plus)")
    print(f"Touchées par la coupe avec B : {touchees} réponse(s) sur 20 (il en faut 0)")
    print(f"Témoins perdus : {perdus} (il en faut 0)")
    print(f"Durée médiane, pour mémoire : A {durees[0]:.1f} s, B {durees[1]:.1f} s")
    if demontrees < 3:
        print("NON DÉMONTRÉ : le défaut ne s'est pas assez montré")
    elif b >= a + 4 and touchees == perdus == 0:
        print("RÈGLE TENUE")
    else:
        print("RÈGLE NON TENUE : aucun gain annoncé")


def main() -> None:
    parseur = argparse.ArgumentParser(description=re.split(r"\n\n", __doc__)[0])
    parseur.add_argument("action", choices=("mesurer", "decider"))
    parseur.add_argument("dossier", nargs="?", type=Path, default=Path("var"))
    parseur.add_argument("--json", type=Path, default=Path("var/essai.json"))
    args = parseur.parse_args()
    if args.action == "mesurer":
        mesurer(args.json, QUESTIONS)
    else:
        decider(args.dossier)


if __name__ == "__main__":
    main()

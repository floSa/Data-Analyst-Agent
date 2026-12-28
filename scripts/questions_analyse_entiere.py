"""Dix questions neuves pour l'analyse Python : sept lisent une grosse table, trois témoins.

Écrites, avec la règle, le 28 décembre 2026, après la correction et avant toute réponse d'un modèle.
Valeurs calculées sans modèle (`docs/mesures/analyse-entiere-2026-12-28/valeurs.py`), sur les
données de démonstration entières puis coupées à 10 000 lignes. Chaque question demande une figure
ou un test statistique, ce qui l'envoie vers le code Python, et une valeur qu'on peut vérifier.

RÈGLE. Gemma 4 26B légère (`gemma-4-26b-lite`), deux passages, version publiée (A, `3ba30c3`) contre
version corrigée (B, branche `analyse-entiere`), mêmes sources, trois questions de front. Une
réponse est « passée par Python » si le nœud d'analyse a tourné. La correction est retenue si :

1. avec A, au moins cinq grosses questions sur sept sont touchées par la coupe (annoncées
   partielles, ou trompeuses) à l'un des passages — sinon « non démontré », quel que soit le reste ;
2. au moins bon des deux passages, sur les dix questions, B a au moins quatre justes de plus que A ;
3. aucune des vingt réponses de B n'est touchée par la coupe ;
4. aucun témoin juste avec A n'est manqué avec B au même passage ;
5. aucune analyse de B n'échoue sur la durée ou la mémoire du bac à sable ;
6. la durée médiane de B ne dépasse pas celle de A de plus de 5 secondes.

    PY=.venv/bin/python bash scripts/mesurer_table_coupee.sh 3ba30c3 questions_analyse_entiere \
        gemma-4-26b-lite
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from statistics import median

from mesure_questions_en_etapes import Question
from questions_table_coupee import etat, mesurer
from questions_tables_entieres import touchee

GROSSES = (
    Question(
        "releves-chauds",
        "telemetrie",
        "Trace l'histogramme des températures relevées dans l'armoire des bornes, et dis combien "
        "de relevés dépassent 35 degrés.",
        "4 145 (table coupée : 77)",
        (4145,),
    ),
    Question(
        "jour-muet",
        "telemetrie",
        "Trace la courbe du nombre de relevés de puissance muets par jour. Quel jour en compte le "
        "plus, et combien ?",
        "320, le 12 juillet 2025 (table coupée : 11, le 11 août)",
        (320,),
    ),
    Question(
        "bornes-arret",
        "telemetrie",
        "Dessine un diagramme en barres du nombre de relevés à 0 kW, borne à l'arrêt, pour chaque "
        "heure de la journée, et donne leur nombre total.",
        "44 197 (table coupée : 806)",
        (44_197,),
    ),
    Question(
        "khi-deux-tarif",
        "exploitation",
        "Fais un test du khi-deux entre le statut des sessions et leur tarif : quelle est la "
        "statistique du test ? Donne deux décimales.",
        "11,70 (table coupée : 5,28)",
        (11.70,),
    ),
    Question(
        "mois-charge",
        "exploitation",
        "Trace la courbe du nombre de sessions par mois de début, tous statuts confondus. Quel "
        "mois en compte le plus, et combien ?",
        "4 192, en juillet (table coupée : 889)",
        (4192,),
    ),
    Question(
        "mois-energie",
        "exploitation",
        "Trace un diagramme en barres de l'énergie totale délivrée par mois de début de session, "
        "en kWh, tous statuts confondus. Quel est le mois le plus fort, et son total ?",
        "153 875,7 kWh, en octobre (table coupée : 32 085,2, en juillet)",
        (153_875.7,),
    ),
    Question(
        "student-week-end",
        "exploitation",
        "Compare par un test de Student l'énergie des sessions commencées le week-end et celle des "
        "sessions commencées en semaine, tous statuts confondus. Donne la valeur p, à trois "
        "décimales.",
        "0,217 (table coupée : 0,073)",
        (0.217,),
    ),
)
TEMOINS = (
    Question(
        "surchauffes",
        "telemetrie",
        "Trace un diagramme en barres du nombre d'incidents réseau par cause. Combien sont dus à "
        "une surchauffe ?",
        "62 (table de 240 lignes, à côté d'une grosse)",
        (62,),
    ),
    Question(
        "clients-flotte",
        "exploitation",
        "Trace un camembert des clients par segment. Combien sont du segment flotte ?",
        "165 (table de 900 lignes, à côté d'une grosse)",
        (165,),
    ),
    Question(
        "ecrans-illisibles",
        "interventions",
        "Trace un diagramme en barres du nombre d'interventions par nature. Combien concernent un "
        "écran illisible ?",
        "152 (fichier CSV, jamais coupé)",
        (152,),
    ),
)
QUESTIONS = GROSSES + TEMOINS


def analyses(releve: dict) -> list[str]:
    return [t for t in releve["trace"] if t.startswith("analysis : ")]


def a_deborde(releve: dict) -> bool:
    """L'analyse s'est arrêtée sur la durée, la mémoire ou la mort du bac à sable."""
    return any(
        re.search(r"statut timeout|MemoryError|conteneur tué|sandbox injoignable|kernel", t, re.I)
        for t in [*analyses(releve), releve["erreur"] or ""]
    )


def decider(dossier: Path) -> None:
    releves = {
        (v, p): {
            r["cle"]: r for r in json.loads((dossier / f"{v}-{p}.json").read_text(encoding="utf-8"))
        }
        for v in "AB"
        for p in (1, 2)
    }
    lus = {cas: {cle: etat(r) for cle, r in rs.items()} for cas, rs in releves.items()}

    def case(cas: tuple[str, int], cle: str) -> str:
        sans = "" if analyses(releves[cas][cle]) else " (sans Python)"
        return lus[cas][cle] + sans

    print("| question | A1 | A2 | B1 | B2 |\n|---|---|---|---|---|")
    for q in QUESTIONS:
        cases = (case((v, p), q.cle) for v in "AB" for p in (1, 2))
        print(f"| `{q.cle}` | " + " | ".join(cases) + " |")

    touches_a = sum(any(touchee(lus["A", p][q.cle]) for p in (1, 2)) for q in GROSSES)
    justes = {cas: sum(e.startswith("juste") for e in etats.values()) for cas, etats in lus.items()}
    a, b = (min(justes[v, p] for p in (1, 2)) for v in "AB")
    touches_b = sum(touchee(e) for p in (1, 2) for e in lus["B", p].values())
    perdus = sum(
        lus["A", p][q.cle].startswith("juste") and not lus["B", p][q.cle].startswith("juste")
        for q in TEMOINS
        for p in (1, 2)
    )
    debordes = sum(a_deborde(r) for p in (1, 2) for r in releves["B", p].values())
    da, db = (median(r["secondes"] for p in (1, 2) for r in releves[v, p].values()) for v in "AB")
    print(
        f"\nTouchées par la coupe avec A : {touches_a} grosse(s) sur 7 (il en faut 5)"
    )
    print(f"Justes au moins bon passage : A {a}, B {b} sur 10 (il en faut 4 de plus)")
    print(f"Touchées par la coupe avec B : {touches_b} réponse(s) sur 20 (il en faut 0)")
    print(f"Témoins perdus : {perdus} (il en faut 0)")
    print(f"Bac à sable débordé avec B : {debordes} (il en faut 0)")
    print(f"Durée médiane : A {da:.1f} s, B {db:.1f} s (5 s de plus au maximum)")
    if touches_a < 5:
        print("NON DÉMONTRÉ : le défaut ne s'est pas assez montré")
    elif b >= a + 4 and touches_b == perdus == debordes == 0 and db <= da + 5:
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

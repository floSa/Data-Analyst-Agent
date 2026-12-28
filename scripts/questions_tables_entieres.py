"""Dix questions neuves : sept croisements qui lisent une grosse table, trois témoins.

Écrites, avec la règle, le 28 décembre 2026, après la correction et avant toute mesure avec un
modèle. Valeurs attendues et valeurs coupées calculées sans modèle, sur les données de démonstration
entières puis coupées à 10 000 lignes (`tests/integration/test_croisement_demonstration.py`).

Aucune source n'est fixée et les croisements nomment leurs deux sources : le 28 décembre, six
questions sur sept posées avec une source de travail n'étaient jamais croisées par le petit modèle
(`docs/mesures/table-coupee-2026-12-28.md`), et la mesure ne disait rien de la coupe.

RÈGLE. Petit modèle du service, deux passages, version qui prévient (A, branche
`temoin-table-coupee`) contre version qui calcule sur tout (B, branche `tables-entieres`) : même
code pour le reste, mêmes sources, trois questions de front au plus. « A croisé » = le plan retenu
porte au moins deux sources. « Touchée par la coupe » = annoncée partielle, ou trompeuse. Une paire
(question, passage) est COMPARABLE si A et B ont croisé toutes les deux. La correction est retenue
si :

1. au moins six paires sur quatorze sont comparables, et au moins trois croisements sur sept sont
   touchés par la coupe avec A — sinon « non démontré », quel que soit le reste ;
2. sur les paires comparables, B a au moins trois réponses justes de plus que A ;
3. aucune des vingt réponses de B n'est touchée par la coupe ;
4. aucun témoin juste avec A n'est manqué avec B au même passage.

« N'a pas croisé » est compté à part, par version : c'est un défaut du choix des sources, pas du
calcul. « A croisé et s'est trompé » avec B, sans coupe, est une erreur de SQL du modèle : comptée
aussi, elle ne pèse que sur le point 2. Les durées sont données, elles ne décident de rien.

    bash scripts/mesurer_table_coupee.sh temoin-table-coupee questions_tables_entieres
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from statistics import median

from mesure_questions_en_etapes import Question
from questions_table_coupee import etat, mesurer

SANS_SOURCE = ""  # la conversation ne porte aucune source de travail

CROISEMENTS = (
    Question(
        "sessions-impayes",
        SANS_SOURCE,
        "En croisant exploitation et facturation, combien de sessions de recharge, tous statuts "
        "confondus, ont été faites par des clients qui ont au moins une facture impayée ?",
        "11 278 (table coupée : 2 408)",
        (11_278,),
    ),
    Question(
        "energie-tech04",
        SANS_SOURCE,
        "En croisant exploitation et interventions, quelle énergie totale, en kWh, ont délivrée "
        "les sessions des stations où le technicien TECH-04 est intervenu au moins une fois pour "
        "un câble endommagé ?",
        "109 042,03 kWh (table coupée : 23 220,83)",
        (109_042.03,),
    ),
    Question(
        "muets-chademo",
        SANS_SOURCE,
        "En croisant telemetrie et exploitation, combien de relevés de puissance muets viennent de "
        "bornes à prise CHAdeMO ?",
        "5 643 (table coupée : 38)",
        (5643,),
    ),
    Question(
        "erreurs-secteur",
        SANS_SOURCE,
        "En croisant exploitation et telemetrie, combien de sessions en erreur ont eu lieu sur les "
        "bornes qui ont connu au moins une coupure secteur ?",
        "194 (table coupée : 35)",
        (194,),
    ),
    Question(
        "maximum-poitiers",
        SANS_SOURCE,
        "En croisant telemetrie et referentiel, quelle est la plus forte puissance, en kW, relevée "
        "sur les bornes de la station Poitiers — Hôpital ? Donne deux décimales.",
        "149,93 kW (table coupée : aucun relevé de cette station)",
        (149.93,),
    ),
    Question(
        "duree-modem",
        SANS_SOURCE,
        "En croisant exploitation et telemetrie, combien de minutes dure en moyenne une session, "
        "tous statuts confondus, sur les bornes qui ont connu au moins un défaut modem ? Arrondis "
        "à deux décimales.",
        "119,94 min (table coupée : 121,55)",
        (119.94,),
    ),
    Question(
        "chaud-occitanie",
        SANS_SOURCE,
        "En croisant telemetrie et referentiel, combien de relevés dépassent 40 degrés dans "
        "l'armoire, pour les bornes des stations d'Occitanie ?",
        "70 (table coupée : 2)",
        (70,),
    ),
)
TEMOINS = (
    Question(
        "impayees-flotte",
        SANS_SOURCE,
        "En croisant facturation et exploitation, combien de factures impayées concernent des "
        "clients du segment flotte ?",
        "32 (deux sources, mais aucune grosse table à lire)",
        (32,),
    ),
    Question(
        "interventions-bretagne",
        SANS_SOURCE,
        "En croisant interventions et referentiel, combien d'interventions portent sur des "
        "stations de Bretagne ?",
        "140 (deux petites sources)",
        (140,),
    ),
    Question(
        "energie-mars",
        SANS_SOURCE,
        "Quelle énergie totale, en kWh, a été délivrée par les sessions commencées en mars 2025 ?",
        "148 737,63 kWh (une seule source, rien n'est coupé)",
        (148_737.63,),
    ),
)
QUESTIONS = CROISEMENTS + TEMOINS


def touchee(verdict: str) -> bool:
    return verdict == "trompeuse" or "partiel" in verdict


def a_croise(releve: dict) -> bool:
    """Le plan retenu porte au moins deux sources (« exploitation, facturation »)."""
    return "," in ((releve["plan"] or {}).get("source") or "")


def decider(dossier: Path) -> None:
    releves = {
        (v, p): {
            r["cle"]: r for r in json.loads((dossier / f"{v}-{p}.json").read_text(encoding="utf-8"))
        }
        for v in "AB"
        for p in (1, 2)
    }
    lus = {cas: {cle: etat(r) for cle, r in rs.items()} for cas, rs in releves.items()}
    croise = {cas: {cle: a_croise(r) for cle, r in rs.items()} for cas, rs in releves.items()}

    def case(cas: tuple[str, int], q: Question) -> str:
        sans = q in CROISEMENTS and not croise[cas][q.cle]
        return lus[cas][q.cle] + (" (n'a pas croisé)" if sans else "")

    print("| question | A1 | A2 | B1 | B2 |\n|---|---|---|---|---|")
    for q in QUESTIONS:
        print(f"| `{q.cle}` | " + " | ".join(case((v, p), q) for v in "AB" for p in (1, 2)) + " |")

    cas_croises = [(q.cle, p) for q in CROISEMENTS for p in (1, 2)]
    paires = [(c, p) for c, p in cas_croises if croise["A", p][c] and croise["B", p][c]]
    touches_a = len({c for c, p in cas_croises if touchee(lus["A", p][c])})
    a, b = (sum(lus[v, p][c].startswith("juste") for c, p in paires) for v in "AB")
    touchees = sum(touchee(e) for p in (1, 2) for e in lus["B", p].values())
    perdus = sum(
        lus["A", p][q.cle].startswith("juste") and not lus["B", p][q.cle].startswith("juste")
        for q in TEMOINS
        for p in (1, 2)
    )
    print()
    for v in "AB":
        sans = sum(not croise[v, p][c] for c, p in cas_croises)
        rates = sum(
            croise[v, p][c] and not lus[v, p][c].startswith("juste") for c, p in cas_croises
        )
        duree = median(r["secondes"] for p in (1, 2) for r in releves[v, p].values())
        print(
            f"{v} : n'a pas croisé {sans} fois sur 14, a croisé sans donner le bon chiffre {rates} "
            f"fois ; durée médiane {duree:.1f} s"
        )
    print(f"Paires comparables : {len(paires)} sur 14 (il en faut 6)")
    print(f"Touchés par la coupe avec A : {touches_a} croisement(s) sur 7 (il en faut 3)")
    print(f"Justes sur les paires comparables : A {a}, B {b} (il en faut 3 de plus)")
    print(f"Touchées par la coupe avec B : {touchees} réponse(s) sur 20 (il en faut 0)")
    print(f"Témoins perdus : {perdus} (il en faut 0)")
    if len(paires) < 6:
        print("NON DÉMONTRÉ : les sources n'ont pas été assez souvent croisées")
    elif touches_a < 3:
        print("NON DÉMONTRÉ : le défaut ne s'est pas assez montré")
    elif b >= a + 3 and touchees == perdus == 0:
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

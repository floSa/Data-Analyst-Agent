"""Dictionnaire de ``ventes``, ancien (A) contre nouveau (B) : applique la règle du relevé.

    uv run python scripts/decision_dictionnaire_ventes.py var/dico

Le dossier porte les ``lot-passage-version.json`` de ``mesurer_dictionnaire_ventes.sh``. Une réponse
fausse compte comme fausse, avertie ou non ; les averties sont aussi données à part.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import mesure_questions_en_etapes as etapes
from decision_filtre import classe, ecart
from questions_dictionnaire_ventes import VALEURS

ATTENDUES = 2 * 2 * sum(len(lot) for lot in etapes.JEUX.values())


def main() -> None:
    lots: dict = {lot: defaultdict(lambda: defaultdict(list)) for lot in etapes.JEUX}
    connues = {q.cle: q for lot in etapes.JEUX.values() for q in lot}
    comptes, averties, pieges, durees = Counter(), Counter(), Counter(), defaultdict(list)
    for chemin in sorted(Path(sys.argv[1]).glob("*-[0-9]-[AB].json")):
        lot, _, version = chemin.stem.split("-")
        for r in json.loads(chemin.read_text(encoding="utf-8")):
            r["avertie"] = "Avertissement sur" in r["reponse"]
            quoi = classe(r)
            if quoi == "avertie":
                averties[lot, version] += 1
                quoi = "fausse"
            juste, piege = VALEURS[r["question"]]
            if quoi == "fausse" and juste != piege:
                texte = "\n".join([r["reponse"], *r["tableaux"]])
                autre = etapes.Question(r["question"], "ventes", "", "", tuple(piege))
                pieges[lot, version] += not etapes.ecart(autre, texte)
            lots[lot][connues[r["question"]].cle][version].append(quoi)
            comptes[lot, version, quoi] += 1
            durees[lot, version].append(r["duree_ms"] / 1000)
    complete = sum(comptes.values()) == ATTENDUES
    if not complete:
        print(f"NON TENUE mesure complète ({sum(comptes.values())} sur {ATTENDUES})\nÉCARTÉ")
        return
    ecarts = {}
    ensembles = {lot: list(q.values()) for lot, q in lots.items()}
    ensembles["tout"] = ensembles["sommes"] + ensembles["temoins"]
    for nom, questions in ensembles.items():
        if nom in lots:
            for v in "AB":
                detail = {c: comptes[nom, v, c] for c in ("juste", "fausse", "ne sait pas")}
                print(
                    f"{nom} {v} : {detail}, dont averties {averties[nom, v]}, erreurs de filtre "
                    f"{pieges[nom, v]} ; {mean(durees[nom, v]):.1f} s"
                )
        for quoi in ("juste", "fausse", "ne sait pas"):
            ecarts[nom, quoi] = valeur, bas, haut = ecart(questions, quoi)
            print(f"  {nom}, {quoi}, B - A : {valeur:+.1f} points (de {bas:+.1f} à {haut:+.1f})")
    for lot, questions in lots.items():
        for cle, q in questions.items():
            if sorted(q["A"]) != sorted(q["B"]):
                print(f"  {lot} {cle} : A {', '.join(q['A'])} ; B {', '.join(q['B'])}")

    gain = ecarts["sommes", "juste"][1] > 0
    perte_justes = -ecarts["temoins", "juste"][0]
    fausses_en_plus = ecarts["temoins", "fausse"][0]
    limite = 4 if gain else 0
    conditions = {
        f"mesure complète ({ATTENDUES})": complete,
        "ensemble : pas moins de justes": ecarts["tout", "juste"][0] >= 0,
        "ensemble : pas plus de fausses": ecarts["tout", "fausse"][0] <= 0,
        f"témoins, {limite} points au plus (gain {'prouvé' if gain else 'non prouvé'})": max(
            perte_justes, fausses_en_plus
        )
        <= limite,
    }
    for condition, tenue in conditions.items():
        print("tenue    " if tenue else "NON TENUE", condition)
    print("RETENU" if all(conditions.values()) else "ÉCARTÉ")


if __name__ == "__main__":
    main()

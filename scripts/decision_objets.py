"""Applique la règle du contrôle des objets comptés (docs/releve-de-livraison.md) à un relevé.

    uv run python scripts/decision_objets.py var/objets

Le dossier porte les ``jeu-passage-version.json`` de ``mesurer_objets.sh`` : A est la version
publiée, B la même avec le contrôle. Le contrôle est rejoué sur les requêtes des deux versions, ce
qui dit exactement ce qu'il y voit. Les sources doivent être semées.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

import mesure_questions_en_etapes as etapes
import questions_objets  # noqa: F401 — remplit etapes.JEUX
from decision_filtre import classe, ecart
from rejouer_objets import ouvrir_les_sources, premier_signale, requetes

FAUTES_MINIMALES = 8
ATTENDUES = 2 * 2 * sum(len(lot) for lot in etapes.JEUX.values())


def main() -> None:
    sources = ouvrir_les_sources()
    connues = {(jeu, q.cle): q for jeu, lot in etapes.JEUX.items() for q in lot}
    lots: dict = {lot: defaultdict(lambda: defaultdict(list)) for lot in ("objets", "témoins")}
    comptes, vus, durees, appels = Counter(), Counter(), defaultdict(list), defaultdict(list)
    for chemin in sorted(Path(sys.argv[1]).glob("*-[0-9]-[AB].json")):
        jeu, _, version = chemin.stem.split("-")
        lot = "témoins" if jeu.startswith("t") else "objets"
        for r in json.loads(chemin.read_text(encoding="utf-8")):
            r["avertie"] = "Avertissement sur" in r["reponse"]
            quoi = classe(r)
            lots[lot][r["question"]][version].append(quoi)
            comptes[lot, version, quoi] += 1
            durees[lot, version].append(r["duree_ms"] / 1000)
            appels[lot, version].append(r["appels_llm"])
            question = connues[jeu, r["question"]]
            # La source du plan, et non celle de la question : l'agent peut en ouvrir une autre.
            trace = "\n".join(r["trace"])
            lue = re.search(r"plan : \w+ sur ([\w-]+)", trace)
            source = sources.get(lue[1] if lue else question.source)
            vu = source and premier_signale(question.message, requetes(trace), source[0])
            if vu:
                vus[lot, version, quoi] += 1
                print(f"vu : {chemin.stem} {r['question']} ({quoi}) {vu.pour_l_utilisateur()}")
    for lot, questions in lots.items():
        for version in "AB":
            lus, faits = durees[lot, version], appels[lot, version]
            detail = {c: n for (g, v, c), n in sorted(comptes.items()) if (g, v) == (lot, version)}
            print(
                f"{lot} {version} : {detail} ; {mean(lus):.1f} s, médiane {median(lus):.1f} s, "
                f"{mean(faits):.1f} appels au modèle"
            )
        for quoi in ("juste", "fausse"):
            valeur, bas, haut = ecart(list(questions.values()), quoi)
            print(f"  {quoi}, B moins A : {valeur:+.1f} points (de {bas:+.1f} à {haut:+.1f})")
    for lot, questions in lots.items():
        for cle, q in questions.items():
            if sorted(q["A"]) != sorted(q["B"]):
                print(f"  {lot} {cle} : A {', '.join(q['A'])} ; B {', '.join(q['B'])}")

    fausses = ecart(list(lots["objets"].values()), "fausse")
    justes = ecart(list(lots["objets"].values()), "juste")[0]
    temoins = ecart(list(lots["témoins"].values()), "juste")[0]
    fautes = sum(n for (_, v, c), n in vus.items() if v == "A" and c != "juste")
    a_tort = sum(n for (_, v, c), n in vus.items() if v == "A" and c == "juste")
    print(f"dans A, le contrôle voit {fautes} réponses non justes et {a_tort} justes")
    if sum(comptes.values()) < ATTENDUES:
        print(f"INCOMPLET : {sum(comptes.values())} réponses sur {ATTENDUES}")
    elif fautes < FAUTES_MINIMALES:
        print("NON CONCLUANT : trop peu de fautes de ce genre")
    elif fausses[2] < 0 and justes > 0 and temoins >= -4 and a_tort <= 1:
        print("RETENU")
    else:
        print("ÉCARTÉ")


if __name__ == "__main__":
    main()

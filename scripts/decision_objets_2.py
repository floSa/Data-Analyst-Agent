"""Second et dernier jugement du contrôle des objets comptés : applique la règle du relevé.

    uv run python scripts/decision_objets_2.py var/objets2

Le dossier porte les ``lot.catalogue-passage-version.json`` de ``mesurer_objets_2.sh``, et les
``.renvois`` notés pendant la mesure. Un signalement à tort se compte sur les réponses servies : une
réponse juste de la version corrigée (B) qui porte l'avertissement du contrôle. Se lance depuis la
copie de référence, dont les sources sont semées.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

import mesure_questions_en_etapes as etapes
from decision_filtre import classe, ecart
from questions_objets_2 import CATALOGUES
from rejouer_objets import premier_signale, requetes

from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source

DU_CONTROLE = "la requête compte des lignes et non des"
ATTENDUES = 2 * 2 * sum(len(lot) for lot in etapes.JEUX.values())


def main() -> None:
    connues = {(jeu, q.cle): q for jeu, lot in etapes.JEUX.items() for q in lot}
    ouvertes: dict = {}
    lots: dict = {lot: defaultdict(lambda: defaultdict(list)) for lot in ("objets", "temoins")}
    comptes, vus, a_tort, renvois = Counter(), Counter(), [], Counter()
    durees, appels = defaultdict(list), defaultdict(list)
    for chemin in sorted(Path(sys.argv[1]).glob("*-[0-9]-[AB].json")):
        jeu, _, version = chemin.stem.split("-")
        lot, catalogue = jeu.split(".")
        for r in json.loads(chemin.read_text(encoding="utf-8")):
            r["avertie"] = "Avertissement sur" in r["reponse"]
            quoi = classe(r)
            lots[lot][jeu, r["question"]][version].append(quoi)
            comptes[lot, version, quoi] += 1
            durees[lot, version].append(r["duree_ms"] / 1000)
            appels[lot, version].append(r["appels_llm"])
            if version == "B" and quoi == "juste" and DU_CONTROLE in r["reponse"]:
                a_tort.append(f"{chemin.stem} {r['question']}")
            question = connues[jeu, r["question"]]
            cle = catalogue, question.source
            if cle not in ouvertes:
                declarees = load_catalog(Path(CATALOGUES[catalogue]))
                ouvertes[cle] = open_source(declarees.get(question.source))
            vu = premier_signale(question.message, requetes("\n".join(r["trace"])), ouvertes[cle])
            if vu:
                vus[lot, version, quoi] += 1
        notes = chemin.with_suffix(".renvois")
        if notes.exists():
            for ligne in notes.read_text(encoding="utf-8").splitlines():
                renvois[lot, json.loads(ligne)[0]] += 1
    ecarts = {}
    for lot, questions in lots.items():
        for version in "AB":
            lus, faits = durees[lot, version], appels[lot, version]
            detail = {c: n for (g, v, c), n in sorted(comptes.items()) if (g, v) == (lot, version)}
            print(
                f"{lot} {version} : {detail} ; {mean(lus):.1f} s, médiane {median(lus):.1f} s, "
                f"{mean(faits):.1f} appels au modèle"
            )
        for quoi in ("juste", "fausse", "ne sait pas"):
            ecarts[lot, quoi] = valeur, bas, haut = ecart(list(questions.values()), quoi)
            print(f"  {quoi}, B moins A : {valeur:+.1f} points (de {bas:+.1f} à {haut:+.1f})")
    for questions in lots.values():
        for (jeu, cle), q in questions.items():
            if sorted(q["A"]) != sorted(q["B"]):
                print(f"  {jeu} {cle} : A {', '.join(q['A'])} ; B {', '.join(q['B'])}")
    print("Pour information, rejeu du contrôle :", dict(vus))
    print("Pour information, signalements pendant la mesure sur les témoins :")
    for (lot, question), n in renvois.items():
        if lot == "temoins":
            print(f"  {n} fois : {question}")
    print("Justes de B avec l'avertissement du contrôle :", a_tort or "aucune")

    fautes = sum(n for (_, v, c), n in vus.items() if v == "A" and c != "juste")
    conditions = {
        f"mesure complète ({sum(comptes.values())} sur {ATTENDUES})": sum(comptes.values())
        == ATTENDUES,
        f"au moins 8 fautes de ce genre dans A ({fautes})": fautes >= 8,
        "objets faux sans avertissement : borne haute sous zéro": ecarts["objets", "fausse"][2] < 0,
        "objets justes : borne basse au-dessus de zéro": ecarts["objets", "juste"][1] > 0,
        "témoins justes : 4 points perdus au plus": ecarts["temoins", "juste"][0] >= -4,
        "une juste de B signalée à tort au plus": len(a_tort) <= 1,
        "objets sans réponse : 4 points de plus au plus": ecarts["objets", "ne sait pas"][0] <= 4,
        "témoins sans réponse : 4 points de plus au plus": ecarts["temoins", "ne sait pas"][0] <= 4,
    }
    for condition, tenue in conditions.items():
        print("tenue    " if tenue else "NON TENUE", condition)
    print("RETENU" if all(conditions.values()) else "ABANDONNÉ")


if __name__ == "__main__":
    main()

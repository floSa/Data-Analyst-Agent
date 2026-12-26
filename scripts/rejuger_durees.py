"""Rejuge les réponses gardées avec le juge corrigé, sans reposer de question.

Deux défauts vus à la lecture des réponses, corrigés pour les deux versions : le piège « 2,03 »
se déclenchait sur n'importe quel « 2 » du texte, et « 9 heures 57 minutes » n'était pas lu comme
597 minutes. Le relevé d'origine n'est pas modifié.

    uv run python scripts/rejuger_durees.py docs/mesures/durees-2026-12-26.jsonl
"""

import csv
import json
import sys
from pathlib import Path

import questions_durees  # noqa: F401 — remplit JEUX
from mesure_ab import JEUX as LANCEMENTS
from mesure_questions_en_etapes import JEUX, classer

PIED_DES_ERREURS = "erreur : "
COLONNES = ("jeu", "passage", "version", "question", "verdict", "pourquoi", "avertie", "reponse")


def main() -> None:
    source = Path(sys.argv[1])
    lignes = [json.loads(x) for x in source.read_text(encoding="utf-8").splitlines()]
    cible, changes = source.with_name(source.stem + "-rejuge.csv"), 0
    with cible.open("w", newline="", encoding="utf-8") as fichier:
        ecrire = csv.DictWriter(fichier, COLONNES, extrasaction="ignore", lineterminator="\n")
        ecrire.writeheader()
        for r in lignes:
            question = next(q for q in JEUX[LANCEMENTS[r["jeu"]][-1]] if q.cle == r["question"])
            erreur = r["pourquoi"].removeprefix(PIED_DES_ERREURS)
            erreur = erreur if erreur != r["pourquoi"] else None
            tableaux, trace = "\n".join(r["tableaux"]), "\n".join(r["trace"])
            verdict, pourquoi = classer(question, erreur, r["reponse"], tableaux, trace)
            if verdict != r["verdict"]:
                changes += 1
                print(r["version"], r["question"], r["verdict"], "->", verdict)
            avertie = "oui" if "Avertissement sur" in r["reponse"] else ""
            nouveau = {"verdict": verdict, "pourquoi": pourquoi, "avertie": avertie}
            ecrire.writerow(r | nouveau | {"reponse": " ".join(r["reponse"].split())[:300]})
    print(f"{changes} verdicts changés, relevé : {cible}")


if __name__ == "__main__":
    main()

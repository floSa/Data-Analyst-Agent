"""Recalcule les tableaux de docs/performances.md depuis les réponses gardées. Aucun modèle appelé.

python docs/mesures/performances-2026-12-28/recalculer.py
"""

import json
from pathlib import Path
from statistics import median

from corriger import charger_questions, corriger_ligne, lire

ICI = Path(__file__).resolve().parent
QUESTIONS = charger_questions(ICI / "questions-60.jsonl")
LIMITE = 30  # secondes, pour 95 % des réponses


def qualite(modele: str) -> dict:
    """Le moins bon des deux passages, pour chaque chiffre."""
    lignes = lire(ICI / "reponses" / f"{modele}.jsonl")
    lots = [[r for r in lignes if r["passage"] == p] for p in (1, 2)]
    notes = [[corriger_ligne(QUESTIONS, r) for r in lot] for lot in lots]
    return {
        "questions": [len(lot) for lot in lots],
        "justes": min(sum(n["verdict"] == "juste" for n in lot) for lot in notes),
        "fausses_sans_avertir": max(
            sum(n["verdict"] == "faux" and not n["avertie"] for n in lot) for lot in notes
        ),
        "mediane_s": round(max(median(r["secondes"] for r in lot) for lot in lots), 1),
    }


def charge(modele: str) -> dict:
    """Pour 1, 2, 4 et 8 personnes : le temps sous lequel arrivent 95 % des réponses."""
    paliers = json.loads((ICI / "charge" / f"{modele}.json").read_text(encoding="utf-8"))
    return {int(n): max(m["duree_95_s"] for m in mesures) for n, mesures in paliers.items()}


def personnes(paliers: dict) -> int:
    tenus = 0
    for n, duree in sorted(paliers.items()):
        if duree > LIMITE:  # aucune panne relevée, à aucun palier
            break
        tenus = n
    return tenus


def main() -> None:
    for modele in ("gemma-4-26b-lite", "chat", "gemma-4-e4b"):
        q, c = qualite(modele), charge(modele)
        print(
            f"{modele:17} {q['justes']} justes sur {min(q['questions'])}, "
            f"{q['fausses_sans_avertir']} fausses sans avertir, {q['mediane_s']} s, "
            f"{personnes(c)} personne(s) ; 95 % sous : "
            + ", ".join(f"{n} -> {d:.1f} s" for n, d in sorted(c.items()))
        )


if __name__ == "__main__":
    main()

"""Applique la règle écrite dans docs/petit-ou-gros-modele.md au Gemma 26B léger. Aucun appel.

python scripts/verdict_leger.py [dossier des relevés]
"""

import json
import statistics
import sys
from pathlib import Path

from decision_filtre import classe

DOSSIER = Path(sys.argv[1] if len(sys.argv) > 1 else "var/modeles")
GROS, LEGER = "gemma-26b-local", "gemma-26b-leger"


def lire(nom: str) -> dict[int, dict[tuple, dict]]:
    passages: dict[int, dict[tuple, dict]] = {1: {}, 2: {}}
    for ligne in (DOSSIER / f"{nom}.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(ligne)
        passages[r["passage"]][r["jeu"], r["cle"]] = r
    return passages


gros, leger = lire(GROS), lire(LEGER)
if any(len(lot) != 60 for p in (gros, leger) for lot in p.values()):
    sys.exit("Passage incomplet : pas de verdict.")
if len({str(r["empreinte"]) for p in (gros, leger) for r in p[2].values()}) != 1:
    sys.exit("Questions ou bases différentes : pas de verdict.")


def justes(passages: dict) -> list[int]:
    return [sum(classe(r) == "juste" for r in passages[p].values()) for p in (1, 2)]


def medianes(passages: dict) -> list[float]:
    return [statistics.median(r["secondes"] for r in passages[p].values()) for p in (1, 2)]


def toujours(passages: dict, voulu: bool) -> set[tuple]:
    """Questions justes aux deux passages (voulu) ou jamais justes (sinon)."""
    return {
        q for q in passages[1] if all((classe(passages[p][q]) == "juste") == voulu for p in (1, 2))
    }


perdues = toujours(gros, True) & toujours(leger, False)
gagnees = toujours(gros, False) & toujours(leger, True)
seuil = min(medianes(gros)) * 2 / 3
juste = min(justes(leger)) >= 55 and len(perdues) <= 3
rapide = max(medianes(leger)) <= seuil
for nom, passages in ((GROS, gros), (LEGER, leger)):
    print(
        f"{nom} : {min(justes(passages))} sur 60 au moins bon passage {justes(passages)}, "
        f"médiane {medianes(passages)} s"
    )
print("perdues aux deux passages :", *sorted(c for _, c in perdues) or ["aucune"])
print("gagnées aux deux passages :", *sorted(c for _, c in gagnees) or ["aucune"])
print(f"justesse gardée : {juste} ; vitesse utile (au plus {seuil:.1f} s) : {rapide}")
print("RÈGLE TENUE" if juste and rapide else "RÈGLE NON TENUE")

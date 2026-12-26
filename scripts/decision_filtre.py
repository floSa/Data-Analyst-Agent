"""Applique au relevé les règles de décision du filtre et des codes (docs/releve-de-livraison.md).

L'écart entre deux versions est apparié : il se calcule question par question, puis se
moyenne sur les questions. Son incertitude vient d'un tirage à deux étages, qui retire les
questions, puis les passages de chaque question.

    uv run python scripts/decision_filtre.py var/ab/releve.csv
"""

import csv
import random
import sys
from collections import defaultdict
from pathlib import Path

INEDITES = ("isimples", "isimplesdemo", "ietapes", "ietapesdemo", "noms", "nomsdemo")
INEDITES += ("cites", "citesdemo")
TIRAGES = 10_000


def classe(ligne: dict[str, str]) -> str:
    """« fausse » : fausse et sûre d'elle. Avec un avertissement du code, elle est « avertie »."""
    if ligne["verdict"] in ("juste", "conforme"):
        return "juste"
    if ligne["verdict"] == "ne sait pas":
        return "ne sait pas"
    return "avertie" if ligne["avertie"] or ligne["verdict"] == "averti" else "fausse"


def ecart(
    questions: list[dict[str, list[str]]], quoi: str, tirages: int = TIRAGES
) -> tuple[float, float, float]:
    """B moins A, en points : la valeur, et les bornes à 95 % de chaque côté."""
    hasard = random.Random(1)

    def part(classes: list[str]) -> float:
        return classes.count(quoi) / len(classes)

    def moyenne(lot: list[dict[str, list[str]]], tirer: bool) -> float:
        choix = (lambda c: hasard.choices(c, k=len(c))) if tirer else (lambda c: c)
        return 100 * sum(part(choix(q["B"])) - part(choix(q["A"])) for q in lot) / len(lot)

    tires = sorted(
        moyenne(hasard.choices(questions, k=len(questions)), True) for _ in range(tirages)
    )
    return moyenne(questions, False), tires[tirages // 20], tires[-tirages // 20]


def lire(releve: Path) -> dict[tuple[str, str], dict[str, list[str]]]:
    questions: dict = defaultdict(lambda: defaultdict(list))
    with releve.open(encoding="utf-8") as fichier:
        for ligne in csv.DictReader(fichier):
            version = "A" if ligne["version"] == "A" else "B"  # publiée sous son nom, « H »
            questions[ligne["jeu"], ligne["question"]][version].append(classe(ligne))
    return questions


def main() -> None:
    questions = lire(Path(sys.argv[1]))
    for jeu in dict.fromkeys(j for j, _ in questions):
        for version in "AB":
            toutes = [c for (j, _), q in questions.items() if j == jeu for c in q[version]]
            comptes = {c: toutes.count(c) for c in ("juste", "fausse", "avertie", "ne sait pas")}
            print(f"{jeu:13} {version} {len(toutes):4} {comptes}")
    inedites = [q for (j, _), q in questions.items() if j in INEDITES] or list(questions.values())
    for quoi in ("fausse", "juste"):
        valeur, bas, haut = ecart(inedites, quoi)
        print(
            f"{len(inedites)} questions, {quoi} : {valeur:+.1f} points, de {bas:+.1f} à {haut:+.1f}"
        )
    for (jeu, cle), q in questions.items():
        if q["A"] != q["B"] or set(q["A"]) != {"juste"}:
            print(f"  {jeu} {cle}", *(v + "=" + "".join(c[0] for c in q[v]) for v in "AB"))


if __name__ == "__main__":
    main()

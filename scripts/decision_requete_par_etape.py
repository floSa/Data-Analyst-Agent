"""Applique la règle de décision « une requête par étape » à un relevé A/B.

La règle est écrite dans docs/releve-de-livraison.md. Le relevé est un CSV : jeu
(metier, unites, etapes), passage, version (A ou B), question, verdict.

    uv run python scripts/decision_requete_par_etape.py docs/mesures/<relevé>.csv
"""

import csv
import random
import sys
from collections import Counter, defaultdict

TIRAGES = 20_000
UNITES = "unites-sorties"


def par_question(lignes: list[dict], jeu: str, version: str, verdict: str) -> dict[str, list[bool]]:
    """Pour chaque question, si chaque passage a reçu ce verdict."""
    recus = defaultdict(list)
    for ligne in lignes:
        unites = jeu == "metier" and ligne["jeu"] == "unites" and ligne["question"] == UNITES
        if ligne["version"] == version and (ligne["jeu"] == jeu or unites):
            recus[ligne["question"]].append(ligne["verdict"] == verdict)
    return recus


def taux(recus: dict[str, list[bool]]) -> float:
    """Moyenne des taux par question : chaque question pèse pareil."""
    return sum(sum(v) / len(v) for v in recus.values()) / len(recus)


def main() -> None:
    random.seed(1)
    with open(sys.argv[1], encoding="utf-8") as fichier:
        lignes = list(csv.DictReader(fichier))
    for jeu in ("etapes", "metier", "unites"):
        for version in "AB":
            verdicts = [x["verdict"] for x in lignes if (x["jeu"], x["version"]) == (jeu, version)]
            print(jeu, version, len(verdicts), dict(Counter(verdicts)))

    a, b = (par_question(lignes, "etapes", v, "faux") for v in "AB")
    baisse, extremes = taux(a) - taux(b), 0
    for _ in range(TIRAGES):
        ma, mb = {}, {}
        for q in a:
            melange = random.sample(a[q] + b[q], len(a[q]) + len(b[q]))
            ma[q], mb[q] = melange[: len(a[q])], melange[len(a[q]) :]
        extremes += taux(ma) - taux(mb) >= baisse - 1e-9
    print(f"1. baisse des fausses : {100 * baisse:.1f} points, p = {extremes / TIRAGES:.3f}")

    a, b = (par_question(lignes, "etapes", v, "juste") for v in "AB")
    print(f"2. justes en étapes : A {100 * taux(a):.1f} %, B {100 * taux(b):.1f} %")

    a, b = (par_question(lignes, "metier", v, "conforme") for v in "AB")
    ecarts = sorted(
        taux({q: random.choices(b[q], k=len(b[q])) for q in b})
        - taux({q: random.choices(a[q], k=len(a[q])) for q in a})
        for _ in range(TIRAGES)
    )
    bas, haut = ecarts[TIRAGES // 20], ecarts[-TIRAGES // 20]
    print(f"3. métier, B - A : {100 * (taux(b) - taux(a)):.1f} points", end="")
    print(f" [{100 * bas:.1f} ; {100 * haut:.1f}]")
    for q in a:
        print(f"4. {q} : A {sum(a[q])}/{len(a[q])}, B {sum(b[q])}/{len(b[q])}")


if __name__ == "__main__":
    main()

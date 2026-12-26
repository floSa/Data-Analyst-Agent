"""Chance que la règle des durées soit tenue, selon le gain réel. Aucun appel au modèle.

Hypothèses : sur la version livrée, une question de durée sur deux est toujours juste, une sur cinq
toujours ratée, les autres hésitent. Le conseil n'agit que sur les réponses ratées : il en rend
justes une part donnée, question par question (le modèle, à température 0, varie peu).

    uv run python scripts/puissance_durees.py
"""

import random

from decision_filtre import ecart

QUESTIONS, ESSAIS = 48, 300
FACONS = ((0.5, 1.0), (0.2, 0.0), (0.3, 0.5))  # part des questions, chance d'être juste


def essai(hasard: random.Random, passages: int, repare: float) -> tuple[float, float, float]:
    lot = []
    for _ in range(QUESTIONS):
        juste = hasard.choices([p for _, p in FACONS], [n for n, _ in FACONS])[0]
        reparee = hasard.random() < repare
        a = [hasard.random() < juste for _ in range(passages)]
        b = [reparee or hasard.random() < juste for _ in range(passages)]
        lot.append({v: ["juste" if x else "fausse" for x in t] for v, t in (("A", a), ("B", b))})
    return ecart(lot, "juste", 300)


def main() -> None:
    hasard = random.Random(0)
    for passages in (1, 2, 3):
        for repare in (0.0, 0.15, 0.3, 0.45, 0.6):
            essais = [essai(hasard, passages, repare) for _ in range(ESSAIS)]
            tenue = sum(bas > 0 for _, bas, _ in essais) / ESSAIS
            moyen = sum(v for v, _, _ in essais) / ESSAIS
            print(
                f"{passages} passage(s), {repare:.0%} des ratées réparées : "
                f"écart moyen {moyen:+.1f}, règle tenue {tenue:.0%}"
            )


if __name__ == "__main__":
    main()

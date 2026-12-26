"""Chance que la règle des noms cités soit tenue, selon la part de fautes évitée.

Chaque question tire sa façon de répondre parmi celles déjà relevées sur la version livrée
(docs/mesures/code-invente-2026-12-26.csv, et ``ca-rade`` : 3 fausses sur 4). La règle appliquée
est celle de ``decision_filtre.py``. Aucun appel au modèle.

    uv run python scripts/puissance_noms_cites.py
"""

import random

from decision_filtre import ecart

# j : juste, f : fausse, n : ne sait pas. Une chaîne par question déjà posée.
RELEVE = {
    "exact": ("jjj", "jjj", "jjj", "jjj", "jjj", "jjj", "jjj", "jjj", "fffj"),
    "approché": ("fff", "fff", "nnj", "jjj", "jjj"),
    "inexistant": ("fff", "jjj", "jjj", "njn"),
    "ignoré": ("fff", "jnj"),
}
QUESTIONS = {"exact": 10, "approché": 10, "inexistant": 11, "ignoré": 9}
NOMS = {"j": "juste", "f": "fausse", "n": "ne sait pas"}
ESSAIS = 200


def mesurer(hasard: random.Random, tirages: int, evite: float, casse: float):
    lot = []
    for groupe, combien in QUESTIONS.items():
        for _ in range(combien):
            facon = hasard.choice(RELEVE[groupe])
            avant = hasard.choices(facon, k=tirages)
            apres = hasard.choices(facon, k=tirages)
            for i, lettre in enumerate(apres):
                if lettre == "f" and hasard.random() < evite:
                    apres[i] = "j" if hasard.random() < 0.8 else "n"
                elif lettre != "f" and hasard.random() < casse:
                    apres[i] = "f"
            lot.append({"A": [NOMS[c] for c in avant], "B": [NOMS[c] for c in apres]})
    return ecart(lot, "fausse", 400)


def main() -> None:
    hasard = random.Random(0)
    for tirages in (1, 2, 3):
        for evite in (0.0, 0.3, 0.5, 0.7, 0.9):
            essais = [mesurer(hasard, tirages, evite, 0.02) for _ in range(ESSAIS)]
            tenue = sum(v <= -10 and haut < 0 for v, _, haut in essais) / ESSAIS
            moyen = sum(v for v, _, _ in essais) / ESSAIS
            print(
                f"{tirages} passage(s), {evite:.0%} des fautes évitées : "
                f"écart moyen {moyen:+.1f}, règle tenue {tenue:.0%}"
            )


if __name__ == "__main__":
    main()

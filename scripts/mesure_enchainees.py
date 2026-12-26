"""Mesure la correction des questions enchaînées, et applique la règle écrite avant la mesure.

A est la version publiée, B la même avec ``agents/retrieval/etapes.py``. Quatre demandes à la fois
au plus, A et B du même paquet côte à côte pour subir la même charge. Chaque réponse est écrite
aussitôt ; la même commande reprend où elle s'est arrêtée. La règle : docs/releve-de-livraison.md,
« Questions enchaînées ».

    uv run python scripts/mesure_enchainees.py ../version-a ../version-b var/enchainees
    uv run python scripts/mesure_enchainees.py --lire var/enchainees
    uv run python scripts/mesure_enchainees.py --puissance
"""

import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
from pathlib import Path

from decision_filtre import ecart, lire
from mesure_ab import exporter
from mesure_par_paquets import PAQUET, lancer

SCRIPT = "questions_enchainees.py"
# Le nom du lot finit par « demo » quand il se pose sur le catalogue de démonstration.
LOTS = {
    "enchainees": "enchainees",
    "enchaineesdemo": "enchainees-demo",
    "temoins": "enchainees-temoins",
    "temoinsdemo": "enchainees-temoins-demo",
}
PANNE = re.compile(r"ModelAPIError|ModelHTTPError|Timeout|Connection error")
COMPLET = 30  # questions enchaînées posées aux deux versions, pour que la règle s'applique


def paquets() -> list[tuple[str, str, int, list[str]]]:
    """Un paquet de chaque lot à tour de rôle : une coupure n'en prive aucun."""
    from questions_enchainees import JEUX

    files = []
    for lot, jeu in LOTS.items():
        cles = [q.cle for q in JEUX[jeu]]
        # Une question sur sept dans chaque paquet : les genres (part, rang...) y sont mêlés.
        cles = [cles[i] for d in range(7) for i in range(d, len(cles), 7)]
        blocs = [cles[i : i + PAQUET] for i in range(0, len(cles), PAQUET)]
        files.append([(lot, jeu, n, bloc) for n, bloc in enumerate(blocs, 1)])
    return [p for tour in zip_longest(*files) for p in tour if p]


def regle(enchainees: list[dict], temoins: list[dict]) -> dict[str, bool]:
    """Les trois conditions, sur des questions posées aux deux versions."""
    gain, bas, _ = ecart(enchainees, "juste")
    fausses, _, _ = ecart(enchainees, "fausse")
    perdus = sum(q["A"] == ["juste"] and q["B"] != ["juste"] for q in temoins)
    return {
        "1. justes : 10 points de plus au moins, borne basse au-dessus de 0": gain >= 10
        and bas > 0,
        "2. fausses : pas plus qu'avant": fausses <= 0,
        "3. témoins : un seul perdu au plus": perdus <= 1,
    }


def oublier_les_pannes(sortie: Path) -> None:
    """Une réponse perdue par une panne du service n'est pas une réponse : la reprise la repose."""
    for releve in sortie.glob("*.json"):
        lignes = json.loads(releve.read_text(encoding="utf-8"))
        gardees = [r for r in lignes if not PANNE.search("\n".join(r["trace"]))]
        if len(gardees) < len(lignes):
            print(releve.stem, ":", len(lignes) - len(gardees), "perdue(s) par une panne")
            releve.write_text(json.dumps(gardees, ensure_ascii=False, indent=1), encoding="utf-8")


def juger(releve: Path) -> None:
    questions = {cle: q for cle, q in lire(releve).items() if q["A"] and q["B"]}
    enchainees = {c: q for c, q in questions.items() if c[0].startswith("enchainees")}
    temoins = {c: q for c, q in questions.items() if c[0].startswith("temoins")}
    for titre, lot in (("enchaînées", enchainees), ("témoins", temoins)):
        print(f"\n{titre} : {len(lot)} questions posées aux deux versions")
        for v in "AB":
            toutes = [c for q in lot.values() for c in q[v]]
            print(f"  {v}", {c: toutes.count(c) for c in sorted(set(toutes))})
        for quoi in ("juste", "fausse") if lot else ():
            print(f"  {quoi} : %+.1f points, de %+.1f à %+.1f" % ecart([*lot.values()], quoi))
        for (_, cle), q in lot.items():
            if {*q["A"], *q["B"]} != {"juste"}:
                print(f"    {cle} : {q['A'][0]} -> {q['B'][0]}")
    if len(enchainees) < COMPLET:
        print(f"\nMoins de {COMPLET} questions : la règle ne s'applique pas encore, reprendre.")
        return
    for condition, tenue in regle([*enchainees.values()], [*temoins.values()]).items():
        print("TENUE    " if tenue else "NON TENUE", condition)


def puissance() -> None:
    """Chances de tenir les conditions 1 et 2, selon la part des échecs que B répare.

    Au départ, 60 % de justes, 25 % de fausses, 15 % de « ne sait pas » : entre les 41 justes sur
    105 et les 80 sur 96 des relevés du 25 et du 26 décembre. B abîme 5 % des justes.
    """
    hasard = random.Random(0)
    for repare in (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7):
        tenue, somme, essais = 0, 0.0, 300
        for _ in range(essais):
            avant = hasard.choices(["juste", "fausse", "ne sait pas"], (60, 25, 15), k=37)
            apres = [
                ("fausse" if hasard.random() < 0.05 else "juste")
                if c == "juste"
                else ("juste" if hasard.random() < repare else c)
                for c in avant
            ]
            paires = [{"A": [a], "B": [b]} for a, b in zip(avant, apres, strict=True)]
            gain, bas, _ = ecart(paires, "juste", 300)
            tenue += gain >= 10 and bas > 0 and ecart(paires, "fausse", 1)[0] <= 0
            somme += gain
        print(
            f"{repare:.0%} des échecs réparés : {somme / essais:+.1f} points de justes en moyenne, "
            f"règle tenue {100 * tenue / essais:.0f} %"
        )


def main() -> None:
    if sys.argv[1] == "--puissance":
        puissance()
        return
    if sys.argv[1] == "--lire":
        oublier_les_pannes(Path(sys.argv[2]))
        juger(exporter(Path(sys.argv[2])))
        return
    a, b, sortie = (Path(x).resolve() for x in sys.argv[1:4])
    sortie.mkdir(parents=True, exist_ok=True)
    oublier_les_pannes(sortie)
    with ThreadPoolExecutor(4) as places:
        lances = [
            places.submit(lancer, *paquet, version, dossier, sortie, SCRIPT)
            for paquet in paquets()
            for version, dossier in (("A", a), ("B", b))
        ]
    for lance in lances:
        lance.result()
    oublier_les_pannes(sortie)
    juger(exporter(sortie))


if __name__ == "__main__":
    main()

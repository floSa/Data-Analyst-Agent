"""Mesure deux versions du code en alternance, et range les verdicts dans un CSV.

Chaque version est un dossier complet du projet (`git worktree add` ou `git archive`),
avec ses sources de démonstration déjà semées. Un passage déjà fait n'est pas refait : la
même commande reprend une mesure interrompue. La règle de décision est dans
docs/releve-de-livraison.md, son calcul dans decision_requete_par_etape.py.

    uv run python scripts/mesure_ab.py ../version-a ../version-b var/ab --etapes 3
"""

import argparse
import csv
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

COLONNES = (
    "jeu",
    "passage",
    "version",
    "question",
    "verdict",
    "pourquoi",
    "secondes",
    "avertie",
    "reponse",
)
METIER, DEMO = (f"sources/{c}/catalogue.yaml" for c in ("metier", "demonstration"))
NOUVELLES = ["questions_nouvelles.py", "--jeu"]
JEUX = {
    "metier": ["mesure_questions_metier.py"],
    "unites": [
        "mesure_questions_metier.py",
        "--seulement",
        "produits-fabriques",
        "unites-sorties",
    ],
    "etapes": ["mesure_questions_en_etapes.py"],
    "demo": ["mesure_parcours_de_demonstration.py"],
    "nsimples": [*NOUVELLES, "nouvelles-simples"],
    "netapes": [*NOUVELLES, "nouvelles-etapes"],
    "rangs": [*NOUVELLES, "rangs"],
    "rangsdemo": [*NOUVELLES, "rangs-demo"],
    **{
        jeu: ["questions_inedites.py", "--jeu", nom]
        for jeu, nom in (
            ("isimples", "inedites-simples"),
            ("isimplesdemo", "inedites-simples-demo"),
            ("ietapes", "inedites-etapes"),
            ("ietapesdemo", "inedites-etapes-demo"),
        )
    },
    **{
        jeu: ["questions_noms.py", "--jeu", nom]
        for jeu, nom in (
            ("noms", "noms"),
            ("nomsdemo", "noms-demo"),
            ("temoins", "temoins"),
            ("temoinsdemo", "temoins-demo"),
        )
    },
    **{
        jeu: ["questions_noms_cites.py", "--jeu", nom]
        for jeu, nom in (
            ("cites", "cites"),
            ("citesdemo", "cites-demo"),
            ("tcites", "temoins-cites"),
            ("tcitesdemo", "temoins-cites-demo"),
        )
    },
    **{
        jeu: ["questions_durees.py", "--jeu", nom]
        for jeu, nom in (
            ("durees", "durees"),
            ("dureesdemo", "durees-demo"),
            ("minutesdemo", "minutes-demo"),
            ("tdurees", "temoins-durees"),
            ("tdureesdemo", "temoins-durees-demo"),
        )
    },
    "ndemo": [*NOUVELLES, "nouvelles-demo"],
}


def lancer(jeu: str, passage: int, version: str, dossier: Path, sortie: Path) -> None:
    releve = sortie / f"{jeu}-{passage:02}-{version}.json"
    if releve.exists():
        return
    # Écrit après chaque réponse, et repris là où il s'est arrêté : le nom définitif attend la fin.
    partiel = releve.with_suffix(".partiel")
    script, *options = JEUX[jeu]
    env = os.environ | {
        "PYTHONPATH": str(dossier / "src"),
        "DAA_CATALOG_PATH": DEMO if jeu.endswith("demo") else METIER,
    }
    with releve.with_suffix(".log").open("a") as journal:
        fin = subprocess.run(
            [sys.executable, f"scripts/{script}", *options, "--tirages", "1", "--json", partiel],
            cwd=dossier,
            env=env,
            stdout=journal,
            stderr=subprocess.STDOUT,
        )
    if fin.returncode == 0:
        partiel.rename(releve)
    print(releve.stem, "fait" if fin.returncode == 0 else f"échec, voir {journal.name}", flush=True)


def exporter(sortie: Path) -> Path:
    cible = sortie / "releve.csv"
    with cible.open("w", newline="", encoding="utf-8") as fichier:
        ecrire = csv.writer(fichier, lineterminator="\n").writerow
        ecrire(COLONNES)
        for releve in sorted(sortie.glob("*.json")):
            jeu, passage, version = releve.stem.split("-")
            for r in json.loads(releve.read_text(encoding="utf-8")):
                reponse = " ".join(r["reponse"].split())[:300]
                secondes = round(r["duree_ms"] / 1000)
                question = r.get("question") or f"{r['tour']} ({r['formulation']})"
                # Dite par le CODE, et cherchée dans la réponse entière, pas dans l'extrait.
                avertie = "oui" if "Avertissement sur" in r["reponse"] else ""
                debut = [jeu, int(passage), version, question, r["verdict"]]
                ecrire([*debut, r["pourquoi"], secondes, avertie, reponse])
    return cible


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("a", type=Path)
    parseur.add_argument("b", type=Path)
    parseur.add_argument("sortie", type=Path)
    for jeu in JEUX:
        parseur.add_argument(f"--{jeu}", type=int, default=0, help="passages par version")
    parseur.add_argument("--en-parallele", type=int, default=4, help="places du service")
    args = parseur.parse_args()
    dossiers = {"A": args.a.resolve(), "B": args.b.resolve()}
    sortie = args.sortie.resolve()
    sortie.mkdir(parents=True, exist_ok=True)

    paires = sorted((p, jeu) for jeu in JEUX for p in range(1, getattr(args, jeu) + 1))
    with ThreadPoolExecutor(args.en_parallele) as groupe:
        for rang, (passage, jeu) in enumerate(paires):
            for version in "AB" if rang % 2 else "BA":
                groupe.submit(lancer, jeu, passage, version, dossiers[version], sortie)
    print(exporter(sortie))


if __name__ == "__main__":
    main()

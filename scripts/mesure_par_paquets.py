"""Juge deux corrections en une mesure, par paquets de cinq questions, avec reprise.

``rapporte`` et ``decrire`` comparent A et R (« combien X nous a-t-il rapporté ? »).

``codes`` et ``listes`` jugent la phrase « introuvable ». Elle réécrit la réponse APRÈS le modèle,
sans rien changer à ce qu'il lit : on pose donc la question à R seule, et la version corrigée se
calcule par rejeu (``rejouer``) avec la fonction du produit. L'écart n'a alors aucun bruit.

Chaque réponse est écrite aussitôt ; la même commande reprend à la question où elle s'est arrêtée.
Seules comptent les questions posées aux deux versions.

    uv run python scripts/mesure_par_paquets.py var/version-a var/version-r var/rap
    uv run python scripts/mesure_par_paquets.py --lire var/rap
    uv run python scripts/mesure_par_paquets.py --puissance
"""

import json
import os
import random
import subprocess
import sys
from contextlib import closing
from itertools import zip_longest
from pathlib import Path

from decision_filtre import ecart, lire
from mesure_ab import DEMO, METIER, exporter

# fichier : (jeu de questions_rapporte.py, versions interrogées)
LOTS = {
    "rapporte": ("rapporte", "AB"),
    "codes": ("codes", "A"),
    "codesdemo": ("codes-demo", "A"),
    "decrire": ("decrire", "AB"),
    "listes": ("listes", "A"),
}
PAQUET = 5


def paquets():
    """Un paquet de chaque lot à tour de rôle : une coupure n'en prive aucun."""
    import questions_rapporte

    files = []
    for lot, (jeu, versions) in LOTS.items():
        cles = [q.cle for q in questions_rapporte.JEUX[jeu]]
        blocs = [cles[i : i + PAQUET] for i in range(0, len(cles), PAQUET)]
        files.append([(lot, jeu, n, bloc, versions) for n, bloc in enumerate(blocs, 1)])
    return [p for tour in zip_longest(*files) for p in tour if p]


def lancer(
    lot,
    jeu,
    numero,
    cles,
    version,
    dossier: Path,
    sortie: Path,
    script: str = "questions_rapporte.py",
) -> None:
    releve = sortie / f"{lot}-{numero:02}-{version}.json"
    if releve.exists() and len(json.loads(releve.read_text(encoding="utf-8"))) == len(cles):
        return
    env = os.environ | {
        "PYTHONPATH": str(dossier / "src"),
        "PYTHONUNBUFFERED": "1",
        "DAA_CATALOG_PATH": DEMO if lot.endswith("demo") else METIER,
    }
    commande = [sys.executable, f"scripts/{script}", "--jeu", jeu, "--tirages", "1"]
    commande += ["--json", str(releve), "--seulement", *cles]
    with releve.with_suffix(".log").open("a") as journal:
        fin = subprocess.run(
            commande, cwd=dossier, env=env, stdout=journal, stderr=subprocess.STDOUT
        )
    print(releve.stem, "fait" if fin.returncode == 0 else f"échec {fin.returncode}", flush=True)


def rejouer(sortie: Path) -> None:
    """La version corrigée des lots posés à une seule version, sans appel au modèle."""
    import questions_rapporte
    from mesure_questions_en_etapes import classer

    from data_analyst_agent.agents.retrieval.agent import nom_introuvable
    from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source
    from data_analyst_agent.agents.retrieval.noms import relier

    for lot, (jeu, versions) in LOTS.items():
        if versions == "AB":
            continue
        catalogue = load_catalog(Path(DEMO if lot.endswith("demo") else METIER))
        sources = {s.name: s for s in catalogue.sources}
        contexte = " ".join(f"{s.name} {s.description or ''}" for s in catalogue.sources)
        questions = {q.cle: q for q in questions_rapporte.JEUX[jeu]}
        for releve in sortie.glob(f"{lot}-*-A.json"):
            lignes = json.loads(releve.read_text(encoding="utf-8"))
            for r in lignes:
                q = questions[r["question"]]
                etape = next((t[12:] for t in r["trace"] if t.startswith("retrieval : ")), None)
                if etape is None:
                    continue  # l'agent n'a pas interrogé la source : rien à réécrire
                with closing(open_source(sources[q.source])) as adapter:
                    dictionnaire = f"{sources[q.source].dictionary_text() or ''} {contexte}"
                    liens = relier(q.message, adapter.schema(), adapter, dictionnaire)
                    sql = None if "aucune n'a abouti" in etape else etape
                    resultat = adapter.run(sql) if sql else None
                phrase, garder = nom_introuvable(q.message, liens, sql, resultat)
                if not phrase:
                    continue
                if garder:
                    r["reponse"] += f"\n\nAvertissement sur ce calcul : {phrase}"
                else:
                    r["reponse"], r["tableaux"] = phrase, []
                r["verdict"], r["pourquoi"] = classer(
                    q, None, r["reponse"], "\n".join(r["tableaux"]), "\n".join(r["trace"])
                )
            cible = releve.with_name(releve.name.replace("-A.json", "-B.json"))
            cible.write_text(json.dumps(lignes, ensure_ascii=False, indent=1), encoding="utf-8")


def juger(releve: Path) -> None:
    questions = {cle: q for cle, q in lire(releve).items() if q["A"] and q["B"]}
    for titre, lots in (
        ("rapporté", ["rapporte"]),
        ("rapporté, témoins", ["decrire"]),
        ("codes", ["codes", "codesdemo"]),
        ("codes, témoins", ["listes"]),
    ):
        lot = {cle: q for cle, q in questions.items() if cle[0] in lots}
        if not lot:
            continue
        print(f"\n{titre} : {len(lot)} questions posées aux deux versions")
        for v in "AB":
            toutes = [c for q in lot.values() for c in q[v]]
            print(f"  {v}", {c: toutes.count(c) for c in dict.fromkeys(sorted(toutes))})
        for quoi in ("fausse", "juste"):
            print(f"  {quoi} : %+.1f points, de %+.1f à %+.1f" % ecart([*lot.values()], quoi))
        for (_, cle), q in lot.items():
            if {*q["A"], *q["B"]} != {"juste"}:
                print(f"    {cle} : {q['A'][0]} -> {q['B'][0]}")


# Le rejeu ne peut pas abîmer une réponse au hasard : 0 % pour les codes, 2 % sinon.
# Réponses de la version livrée à des questions du même genre, relevé du 26 décembre :
# « rapporté » : guidon, cyclomarket, deux-clients fausses ; pedalier, bordeau justes.
# Codes : besaces, charrettes, echappees, gravel, stations justes ; sentiers et verrous fausses.
AVANT = {
    "rapporté": (20, "fffjj", 8, "jjj", 10, 0.02),
    "codes": (45, "fffjjjjjjjjjjjjjjj", 0, "j", 5, 0.0),
}


def puissance() -> None:
    hasard = random.Random(0)
    noms = {"f": "fausse", "j": "juste"}
    for lot, (nommes, facon, absents, facon_absents, seuil, casse) in AVANT.items():
        for evite in (0.0, 0.3, 0.5, 0.7, 0.9):
            tenue, somme = 0, 0.0
            for _ in range(300):
                avant = hasard.choices(facon, k=nommes) + hasard.choices(facon_absents, k=absents)
                apres = [
                    "j"
                    if c == "f" and hasard.random() < evite
                    else "f"
                    if c == "j" and hasard.random() < casse
                    else c
                    for c in avant
                ]
                paires = [
                    {"A": [noms[a]], "B": [noms[b]]} for a, b in zip(avant, apres, strict=True)
                ]
                valeur, _, haut = ecart(paires, "fausse", 300)
                tenue += valeur <= -seuil and haut < 0
                somme += valeur
            print(
                f"{lot}, {evite:.0%} des fautes évitées : écart moyen {somme / 300:+.1f}, "
                f"seuil {seuil} points tenu {tenue / 3:.0f} %"
            )


def main() -> None:
    if sys.argv[1] == "--puissance":
        puissance()
    elif sys.argv[1] == "--lire":
        sortie = Path(sys.argv[2])
        rejouer(sortie)
        juger(exporter(sortie))
    else:
        a, r, sortie = (Path(x).resolve() for x in sys.argv[1:4])
        sortie.mkdir(parents=True, exist_ok=True)
        for rang, (lot, jeu, numero, cles, versions) in enumerate(paquets()):
            for version in versions[:: 1 if rang % 2 else -1]:
                dossier = a if versions == "AB" and version == "A" else r
                lancer(lot, jeu, numero, cles, version, dossier, sortie)
        rejouer(sortie)
        juger(exporter(sortie))


if __name__ == "__main__":
    main()

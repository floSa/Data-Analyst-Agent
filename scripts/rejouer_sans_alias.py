"""Rejoue le contrôle des sommes, avant et après le rattachement des colonnes sans alias.

    uv run python scripts/rejouer_sans_alias.py dossier-de-releves/ releve.csv ...

Sans appel au modèle. Chaque réponse gardée est jugée deux fois : comme avant (une colonne sans
alias fait taire le contrôle), puis comme aujourd'hui. Affiche les réponses signalées en plus.
Les sources des trois catalogues doivent être semées.
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from pathlib import Path

from rejouer_objets import lire, questions_connues, requetes

from data_analyst_agent.agents.analysis.consigne import FiltreMonte
from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source
from data_analyst_agent.agents.retrieval.verification import (
    colonnes_par_table,
    somme_multipliee,
    somme_sql_sans_son_filtre,
    sonde_de_l_adaptateur,
)

CATALOGUES = (
    "sources/metier/catalogue.yaml",
    "sources/demonstration/catalogue.yaml",
    "tests/catalogues/realiste/catalogue.yaml",
)
csv.field_size_limit(10**9)


def ouvrir() -> dict[tuple[str, str], dict]:
    """Chaque source, et par catalogue toutes ses sources montées ensemble, tables préfixées."""
    sources = {}
    for chemin in CATALOGUES:
        croisees = {"noms": {}, "colonnes": {}, "sondes": {}, "filtres": []}
        for s in load_catalog(Path(chemin)).sources:
            adaptateur = open_source(s)
            schema = adaptateur.schema()
            sonde = sonde_de_l_adaptateur(adaptateur, schema)
            seule = {
                "noms": {t.name.lower(): t.name for t in schema.tables},
                "colonnes": colonnes_par_table(schema),
                "sondes": {t.name.lower(): (sonde, t.name) for t in schema.tables},
                "filtres": [(s, FiltreMonte(s.name, "", s.filtre_des_sommes))]
                if s.filtre_des_sommes
                else [],
            }
            sources[chemin, s.name] = seule
            for champ in ("noms", "colonnes", "sondes"):
                for table, valeur in seule[champ].items():
                    nom = f"{s.name}_{table}".lower()
                    croisees[champ][nom] = nom if champ == "noms" else valeur
            if s.filtre_des_sommes:
                croisees["filtres"].append(
                    (s, FiltreMonte(s.name, f"{s.name}_", s.filtre_des_sommes))
                )
        sources[chemin, "croisées"] = croisees
    return sources


def juger(sql: str, question: str, source: dict, apres: bool) -> list[str]:
    def sonde(table: str, colonne: str):
        interroger, nom = source["sondes"][table.lower()]
        return interroger(nom, colonne)

    filtres = [f for s, f in source["filtres"] if not s.filtre_des_sommes.leve_par(question)]
    colonnes = source["colonnes"] if apres else None
    vus = {
        "multipliée": somme_multipliee(sql, source["noms"], sonde, colonnes),
        "filtre": somme_sql_sans_son_filtre(sql, source["noms"], filtres, colonnes),
    }
    return [quoi for quoi, vu in vus.items() if vu]


def tables_lues(sql: str) -> set[str]:
    return {m.lower() for m in re.findall(r"(?:FROM|JOIN)\s+\"?(\w+)", sql, re.IGNORECASE)}


def toutes_les_reponses(chemins: list[Path]):
    for chemin in chemins:
        fichiers = sorted(chemin.rglob("*")) if chemin.is_dir() else [chemin]
        for f in fichiers:
            if ".venv" in f.parts or f.suffix not in (".json", ".jsonl", ".csv"):
                continue
            try:
                if f.suffix == ".csv":
                    with f.open(encoding="utf-8") as ouvert:
                        lues = list(csv.DictReader(ouvert))
                else:
                    lues = lire(f)
            except (ValueError, UnicodeDecodeError):
                continue
            yield from ((f, r) for r in lues if isinstance(r, dict) and r.get("verdict"))


def main() -> None:
    connues = questions_connues()
    par_cle = {cle: texte for (cle, _), texte in connues.items()}
    sources = ouvrir()
    comptes, vus = Counter(), set()
    for fichier, r in toutes_les_reponses([Path(a) for a in sys.argv[1:]]):
        trace = r.get("trace") or r.get("sql") or ""
        trace = "\n".join(map(str, trace)) if isinstance(trace, list) else str(trace)
        if "retrieval : " not in trace and re.match(r"\s*(SELECT|WITH)\b", trace, re.IGNORECASE):
            trace = f"retrieval : {trace}"
        cle = (r.get("question") or r.get("cle"), trace, str(r.get("reponse"))[:300], str(r.get("duree_ms")))
        if cle in vus:
            continue
        vus.add(cle)
        lues = requetes(trace)
        if not lues:
            comptes["sans SQL gardé"] += 1
            continue
        tables = tables_lues(" ".join(lues))
        # Le relevé d'un jeu « realiste » dit son catalogue ; sinon, le plus de tables communes.
        rangees = sorted(
            sources, key=lambda c: ("realiste" in c[0]) != ("realiste" in str(fichier))
        )
        choisie = max(rangees, key=lambda c: len(tables & set(sources[c]["noms"])))
        if not tables & set(sources[choisie]["noms"]):
            comptes["source inconnue"] += 1
            continue
        verdict = {"conforme": "juste", "fausse": "faux", "avertie": "averti"}.get(
            r["verdict"], r["verdict"]
        )
        nom = str(r.get("question") or r.get("cle") or "")
        question = nom if " " in nom else connues.get((nom, choisie[1])) or par_cle.get(nom, "")
        avant = {q for s in lues for q in juger(s, question, sources[choisie], False)}
        apres = {q for s in lues for q in juger(s, question, sources[choisie], True)}
        etat = "déjà signalée" if avant else "rien"
        if apres - avant:
            etat = "EN PLUS"
            print(f"EN PLUS {verdict} {'+'.join(sorted(apres - avant))} {choisie[1]} {nom}")
            print(f"    {question or 'QUESTION INCONNUE'} [{fichier}]")
            print(f"    {' // '.join(' '.join(s.split()) for s in lues)[:900]}")
            print(f"    {' '.join(str(r.get('reponse')).split())[:220]}")
        if avant - apres:
            print("PERDUE", nom, avant - apres)
        comptes[f"{verdict} : {etat}"] += 1
    for cle, n in sorted(comptes.items()):
        print(n, cle)


if __name__ == "__main__":
    main()

"""Rejoue le contrôle des objets comptés sur des réponses gardées, sans appeler le modèle.

    uv run python scripts/rejouer_objets.py dossier-de-releves/ releve.jsonl ...

Il faut la question entière : elle est retrouvée par sa clé dans les jeux de questions. Affiche les
réponses signalées par verdict, chacune avec sa requête. Les sources doivent être semées.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

import mesure_dictionnaire_assiste as assiste
import mesure_questions_en_etapes as etapes

from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source
from data_analyst_agent.agents.retrieval.etapes import decouper
from data_analyst_agent.agents.retrieval.objets import ObjetRepete, objet_compte, objet_repete

FIN = re.compile(r"\n(?:second calcul|synthesize|system|plan|analysis|charts?|ml|\w+) : ")


def lire(chemin: Path) -> list[dict]:
    if chemin.is_dir():
        return [r for f in sorted(chemin.rglob("*.json*")) for r in lire(f)]
    texte = chemin.read_text(encoding="utf-8")
    if chemin.suffix == ".jsonl":
        return [json.loads(ligne) for ligne in texte.splitlines()]
    lu = json.loads(texte)
    return [r for r in lu if isinstance(r, dict)] if isinstance(lu, list) else []


def questions_connues() -> dict[tuple[str, str], str]:
    """Le texte par (clé, source) : une même clé a pu servir dans deux jeux."""
    trouvees = {}
    for chemin in sorted(Path(__file__).parent.glob("questions_*.py")):
        module = importlib.import_module(chemin.stem)
        jeux = [q for lot in etapes.JEUX.values() for q in lot]
        for valeur in vars(module).values():  # les jeux qu'un module n'inscrit pas dans JEUX
            if isinstance(valeur, tuple):
                jeux += [q for q in valeur if isinstance(q, etapes.Question)]
        trouvees |= {(q.cle, q.source): q.message for q in jeux}
    trouvees |= {(q[0], q[1]): q[2] for q in (*assiste.SENS, *assiste.TEMOINS)}
    return trouvees


def requetes(trace: str) -> list[str]:
    """Les requêtes servies ; une question en étapes en sert plusieurs, l'une sous l'autre."""
    morceaux = [FIN.split(m)[0] for m in trace.split("retrieval : ")[1:]]
    blocs = [
        b
        for m in morceaux
        for b in re.split(r";\s*\n|\n\s*\n(?=(?:SELECT|WITH)\b)", m)
        if b.strip()
    ]
    return [b for b in blocs if re.match(r"\s*(SELECT|WITH)\b", b, re.IGNORECASE)]


def la_source(sql: str, sources: dict) -> str:
    """Celle qui porte le plus de tables de la requête, quand le relevé ne la nomme pas."""
    lues = {m.lower() for m in re.findall(r"(?:FROM|JOIN)\s+\"?(\w+)", sql, re.IGNORECASE)}
    return max(sources, key=lambda n: len(lues & sources[n][1]))


def ouvrir_les_sources() -> dict[str, tuple]:
    """Chaque source des deux catalogues, avec les noms de ses tables."""
    return {
        s.name: ((a := open_source(s)), {t.name.lower() for t in a.schema().tables})
        for nom in ("metier", "demonstration")
        for s in load_catalog(Path("sources") / nom / "catalogue.yaml").sources
    }


def premier_signale(question: str, lues: list[str], adaptateur) -> ObjetRepete | None:
    """Ce que le contrôle aurait dit de la première requête fautive parmi celles servies."""
    demandes = decouper(question)
    vus = (
        objet_repete(question, sql, adaptateur, demandes, lues[:rang])
        for rang, sql in enumerate(lues)
    )
    return next((v for v in vus if v), None)


def main() -> None:
    connues = questions_connues()
    sources = ouvrir_les_sources()
    comptes, vus = Counter(), set()
    chemins = [Path(a) for a in sys.argv[1:] if a != "--tout"]
    for r in (r for chemin in chemins for r in lire(chemin)):
        trace = r.get("trace") or ""
        trace = "\n".join(map(str, trace)) if isinstance(trace, list) else trace
        cle = (r.get("question"), trace, str(r.get("reponse"))[:300])
        if cle in vus or "verdict" not in r:
            continue
        vus.add(cle)
        if "retrieval : " not in trace and (seule := r.get("sql") or trace):
            trace = f"retrieval : {seule}"
        lue = re.search(r"plan : \w+ sur ([\w-]+)", trace)
        source = lue[1] if lue else r.get("source", "")
        lues = requetes(trace)
        source = source or la_source(" ".join(lues), sources)
        # Certains relevés gardent la question entière, et non sa clé.
        texte = r["question"] if " " in r["question"] else ""
        question = texte or connues.get((r["question"], source))
        if question is None or source not in sources or not lues:
            comptes["non rejouée : " + ("sans SQL" if question else "question ou source")] += 1
            continue
        verdict = {"conforme": "juste", "fausse": "faux"}.get(r["verdict"], r["verdict"])
        trouve = premier_signale(question, lues, sources[source][0])
        nomme = "objet nommé" if objet_compte(question) else "aucun objet"
        comptes[f"{verdict}, {nomme} : {'signalé' if trouve else 'rien'}"] += 1
        if trouve or ("--tout" in sys.argv and verdict != "juste" and nomme == "objet nommé"):
            etat = "SIGNALÉ" if trouve else "rien"
            print(f"{etat} {verdict} {r['question']} : {question}")
            print(f"    {' // '.join(' '.join(s.split()) for s in lues)[:900]}")
            print(f"    {trouve.pour_l_utilisateur() if trouve else ''}")
    for cle, n in sorted(comptes.items()):
        print(n, cle)


if __name__ == "__main__":
    main()

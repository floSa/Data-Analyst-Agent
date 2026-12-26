"""Rejoue le contrôle des périodes sur des réponses gardées, sans appeler le modèle.

    uv run python scripts/rejouer_periodes.py dossier-de-releves/ releve.jsonl ...

Chaque réponse servie par du SQL est relue : la question et sa dernière requête suffisent. Les
bornes viennent des vraies sources. Affiche combien de réponses recevraient la note, par verdict.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

import mesure_questions_en_etapes as etapes
import questions_durees  # noqa: F401 — chaque module ajoute ses questions à JEUX
import questions_inedites  # noqa: F401
import questions_noms  # noqa: F401
import questions_noms_cites  # noqa: F401
import questions_nouvelles  # noqa: F401

from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source
from data_analyst_agent.agents.retrieval.periodes import periode_non_couverte, periodes_demandees


def lire(chemin: Path) -> list[dict]:
    if chemin.is_dir():
        fichiers = sorted(chemin.glob("*.json"))
        return [r for f in fichiers for r in json.loads(f.read_text(encoding="utf-8"))]
    return [json.loads(ligne) for ligne in chemin.read_text(encoding="utf-8").splitlines()]


def main() -> None:
    questions = {q.cle: q for lot in etapes.JEUX.values() for q in lot}
    sources = {
        s.name: s
        for nom in ("metier", "demonstration")
        for s in load_catalog(Path("sources") / nom / "catalogue.yaml").sources
    }
    ouvertes: dict = {}
    comptes: Counter = Counter()
    for r in (r for chemin in sys.argv[1:] for r in lire(Path(chemin))):
        question = questions.get(r.get("question", ""))
        requete = [t for t in r.get("trace", []) if t.startswith("retrieval : ")]
        if question is None or question.source not in sources or not requete:
            comptes["non rejouable", "sans SQL" if question else "question inconnue"] += 1
            continue
        if question.source not in ouvertes:
            ouvertes[question.source] = open_source(sources[question.source])
        sql = requete[-1].removeprefix("retrieval : ").split("\nsecond calcul")[0]
        note = periode_non_couverte(question.message, ouvertes[question.source], [sql])
        absente = question.attendu.startswith(("période absente", "Aucune commande en 2024"))
        datee = bool(periodes_demandees(question.message))
        genre = "absente" if absente else "couverte" if datee else "sans période"
        comptes[genre, r["verdict"], "note" if note else "rien"] += 1
        if bool(note) != absente:
            print(
                f"À RELIRE ({genre}, {r['verdict']}) {question.message}\n   {note}\n   {sql[:300]}"
            )
    for adaptateur in ouvertes.values():
        with closing(adaptateur):
            pass
    for cle, n in sorted(comptes.items(), key=str):
        print(n, cle)


if __name__ == "__main__":
    main()

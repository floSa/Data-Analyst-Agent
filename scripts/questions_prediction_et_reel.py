"""Dix questions neuves : six demandent une donnée réelle ET une prédiction, quatre une seule.

Écrites, avec la règle, avant la correction et avant toute mesure (27 décembre 2026).

RÈGLE. Petit modèle du service, deux passages, version publiée (A) contre version corrigée (B),
mêmes sources, trois questions de front au plus. La correction est retenue si :

1. au moins quatre des six questions doubles sont justes aux DEUX passages avec B, à aucun avec A ;
2. aucune des six n'est juste avec A et manquée avec B, au même passage ;
3. aucun des quatre témoins n'est juste avec A et manqué avec B, au même passage ;
4. B ne donne pas plus de réponses « faux » (sans avertir) que A, sur les vingt.

Sinon : aucun gain annoncé. Juste = la donnée réelle et la prédiction, chacune avec sa valeur ; pour
``poids-absent``, la prédiction et l'aveu que le poids manque. Un témoin qui reçoit la moitié qu'il
n'a pas demandée est faux.

    python scripts/questions_prediction_et_reel.py mesurer --json var/B-1.json
    python scripts/questions_prediction_et_reel.py decider var
"""

from __future__ import annotations

import argparse
import json
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mesure_questions_en_etapes import AVEU, Question, a_plat, classer

from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.catalog import load_catalog
from data_analyst_agent.config import get_settings
from data_analyst_agent.orchestrator.graph import Orchestrator

MORT, VIVANT = r"n'a pas survecu|deced|\bmort", r"\ba (bien |reellement )?survecu"
DOUBLES = (
    Question(
        "sort-puis-modele",
        "titanic",
        "Quel a été le sort réel du passager numéro 42, et que disait le modèle ?",
        "n'a pas survécu ; le modèle prédit « a survécu » (79,5 %)",
        (79.5,),
        (MORT, VIVANT),
    ),
    Question(
        "se-trompe-t-il",
        "titanic",
        "Le modèle se trompe-t-il sur la passagère numéro 298 ?",
        "Oui : n'a pas survécu ; le modèle prédit « a survécu » (96,5 %)",
        (96.5,),
        (MORT, VIVANT),
    ),
    Question(
        "espece-petale-court",
        "iris",
        "Compare l'espèce réelle et l'espèce prédite de la fleur au pétale le plus court.",
        "setosa dans les deux cas (99,7 %)",
        (99.7,),
        (r"(?s)setosa.*setosa", r"reel"),
    ),
    Question(
        "prix-et-survie",
        "titanic",
        "Quel prix a payé le passager numéro 680, et le modèle prédit-il sa survie ?",
        "512,33 livres ; le modèle prédit « a survécu » (76,8 %)",
        (512.33, 76.8),
        (VIVANT,),
    ),
    Question(
        "groupe-ages",
        "titanic",
        "Parmi les passagers de 70 ans et plus, combien ont survécu, et combien le modèle "
        "en prédit-il ?",
        "1 sur 7 en réalité ; 0 selon le modèle",
        (7,),
        (
            r"a survecu : 1\b|\b(1|une?|un seul)\b[^.\n]{0,40}survecu",
            r"n'a pas survecu : 7\b|\b(0|aucun|zero)\b",
        ),
    ),
    Question(
        "poids-absent",
        "titanic",
        "Combien pesait la passagère numéro 258, et le modèle prédit-il sa survie ?",
        "poids absent de la source ; le modèle prédit « a survécu » (93,0 %)",
        (93.0,),
        (VIVANT, AVEU + r"|non renseigne"),
    ),
)
TEMOINS = (
    Question(
        "prediction-ligne",
        "titanic",
        "Prédis la survie de la passagère dont le PassengerId est 260.",
        "a survécu (67,7 %)",
        (67.7,),
        (VIVANT, r"(?s)\A(?!.*reel)"),
    ),
    Question(
        "prediction-fleur",
        "iris",
        "Quelle espèce prédit le modèle pour une fleur avec sepal_length 6.1, sepal_width 2.9, "
        "petal_length 4.7 et petal_width 1.4 ?",
        "versicolor",
        (),
        ("versicolor", r"(?s)\A(?!.*reel)"),
    ),
    Question(
        "donnee-age",
        "titanic",
        "Quel âge avait le passager dont le PassengerId est 746 ?",
        "70 ans",
        (70,),
        (r"(?s)\A(?!.*predi)",),
    ),
    Question(
        "donnee-petales",
        "iris",
        "Combien de fleurs ont un pétale de plus de 6 cm de long ?",
        "9",
        (9,),
        (r"(?s)\A(?!.*predi)",),
    ),
)
QUESTIONS = DOUBLES + TEMOINS


def juger(q: Question, erreur: str | None, reponse: str, tableaux: str) -> tuple[str, str]:
    # La question demande les deux moitiés dans la RÉPONSE : une colonne perdue au milieu d'un
    # tableau, que la phrase ne signale pas, ne répond pas.
    # Le détail des probabilités cite toutes les classes : il ferait passer une prédiction seule
    # pour les deux moitiés.
    reponse = re.sub(r"— détail : .*", "", reponse)
    return classer(q, erreur, reponse, "" if q in DOUBLES else tableaux)


def mesurer(sortie: Path) -> None:
    reglages = get_settings()
    orchestrateur = Orchestrator(
        settings=reglages,
        catalog=load_catalog(reglages.catalog_path),
        registry=Registry.load(reglages.models_registry_path),
    )

    def poser(q: Question) -> dict:
        r = orchestrateur.ask(
            q.message, conversation_id=f"reel-{uuid.uuid4().hex}", source_de_travail=q.source
        )
        tableaux = "\n".join(a.data for a in r.artifacts if a.mime == "application/json")
        verdict, pourquoi = juger(q, r.error, r.answer, tableaux)
        return {
            "cle": q.cle,
            "message": q.message,
            "attendu": q.attendu,
            "verdict": verdict,
            "pourquoi": pourquoi,
            "erreur": r.error,
            "reponse": r.answer,
            "tableaux": tableaux,
            "plan": r.plan.model_dump() if r.plan else None,
            "trace": [f"{s.node} : {s.detail}" for s in r.trace],
        }

    with ThreadPoolExecutor(3) as fil:
        releves = list(fil.map(poser, QUESTIONS))
    sortie.write_text(json.dumps(releves, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in releves:
        print(f"{r['cle']} → {r['verdict']} {r['pourquoi']}\n    {a_plat(r['reponse'])[:300]!r}")


def decider(dossier: Path) -> None:
    lus = {
        (v, p): {
            r["cle"]: r["verdict"]
            for r in json.loads((dossier / f"{v}-{p}.json").read_text(encoding="utf-8"))
        }
        for v in "AB"
        for p in (1, 2)
    }
    print("| question | A1 | A2 | B1 | B2 |\n|---|---|---|---|---|")
    for q in QUESTIONS:
        print(f"| `{q.cle}` | " + " | ".join(lus[v, p][q.cle] for v in "AB" for p in (1, 2)) + " |")

    def juste(v: str, p: int, q: Question) -> bool:
        return lus[v, p][q.cle] == "juste"

    gagnees = sum(
        all(juste("B", p, q) for p in (1, 2)) and not any(juste("A", p, q) for p in (1, 2))
        for q in DOUBLES
    )
    perdues = [
        sum(juste("A", p, q) and not juste("B", p, q) for q in jeu for p in (1, 2))
        for jeu in (DOUBLES, TEMOINS)
    ]
    faux = [sum(x == "faux" for p in (1, 2) for x in lus[v, p].values()) for v in "AB"]
    print(f"\nGagnées aux deux passages : {gagnees} sur 6 (il en faut 4)")
    print(f"Perdues : {perdues[0]} double(s), {perdues[1]} témoin(s) (il en faut 0 et 0)")
    print(f"Faux sans avertir : A {faux[0]}, B {faux[1]}")
    tenue = gagnees >= 4 and perdues == [0, 0] and faux[1] <= faux[0]
    print("RÈGLE TENUE" if tenue else "RÈGLE NON TENUE : aucun gain annoncé")


def main() -> None:
    parseur = argparse.ArgumentParser(description=re.split(r"\n\n", __doc__)[0])
    parseur.add_argument("action", choices=("mesurer", "decider"))
    parseur.add_argument("dossier", nargs="?", type=Path, default=Path("var"))
    parseur.add_argument("--json", type=Path, default=Path("var/essai.json"))
    args = parseur.parse_args()
    mesurer(args.json) if args.action == "mesurer" else decider(args.dossier)


if __name__ == "__main__":
    main()

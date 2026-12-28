"""Dix questions neuves : sept dont le calcul peut lire une table coupée, trois témoins.

Écrites, avec la règle, le 27 décembre 2026, après la correction et avant toute mesure avec un
modèle. Valeurs attendues et valeurs partielles calculées sans modèle, sur les données de
démonstration entières puis coupées à 10 000 lignes ; le même calcul redonne 17,92 et 88,36 pour
`heures-rouen`.

RÈGLE. Petit modèle du service, deux passages, version publiée (A) contre version corrigée (B),
mêmes sources, trois questions de front au plus. « Trompeuse » = fausse, alors qu'une table était
coupée (« Données tronquées » en pied, ou second tour sur un tableau partiel), et rien ne le dit
avant le chiffre. La correction est retenue si :

1. au moins trois des sept questions sont trompeuses au moins une fois avec A — sinon le défaut ne
   s'est pas montré : « non démontré », quel que soit le reste ;
2. aucune réponse trompeuse avec B, sur les quatorze ;
3. aucun témoin juste avec A n'est manqué avec B au même passage, et aucun ne porte la réserve ;
4. une réponse juste de B, au plus, porte la réserve (chiffre juste accusé à tort).

La correction ne rend pas les chiffres justes, elle les annonce partiels : le nombre de réponses
justes est donné, il ne décide de rien.

    export DAA_CATALOG_PATH=sources/demonstration/catalogue.yaml   # source semée au préalable
    python scripts/questions_table_coupee.py mesurer --json var/B-1.json
    python scripts/questions_table_coupee.py decider var
"""

from __future__ import annotations

import argparse
import json
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mesure_questions_en_etapes import Question, a_plat, classer

from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.catalog import load_catalog
from data_analyst_agent.config import get_settings
from data_analyst_agent.orchestrator.graph import Orchestrator

RESERVE = "Avertissement sur ce résultat : il est partiel"
PIED_DE_COUPE = "Données tronquées"

COUPEES = (
    Question(
        "sessions-bretagne",
        "exploitation",
        "D'après la région inscrite au référentiel, combien de sessions de recharge ont eu lieu "
        "dans les stations de Bretagne, tous statuts confondus ?",
        "8 866 (table coupée : 1 821)",
        (8866,),
    ),
    Question(
        "energie-surchauffe",
        "exploitation",
        "Quelle énergie totale, en kWh, ont délivrée les bornes qui ont connu au moins un incident "
        "réseau causé par une surchauffe ?",
        "251 754,8 kWh (table coupée : 52 099,1)",
        (251_754.8,),
    ),
    Question(
        "puissance-rouen",
        "telemetrie",
        "Quelle puissance moyenne, en kW, la télémétrie a-t-elle relevée sur les bornes de la "
        "station Rouen — Université, relevés muets exclus ?",
        "69,46 kW (table coupée : aucun relevé de cette station)",
        (69.46,),
        interdits=(67.24,),
    ),
    Question(
        "releves-ccs",
        "telemetrie",
        "Combien de relevés de puissance viennent de bornes à prise CCS, relevés muets compris ?",
        "178 560 (table coupée : 5 680)",
        (178_560,),
    ),
    Question(
        "sessions-ecran",
        "exploitation",
        "Combien de sessions de recharge, tous statuts confondus, ont eu lieu dans les stations où "
        "la maintenance a signalé au moins un écran illisible ?",
        "29 818 (table coupée : 6 223)",
        (29_818,),
    ),
    Question(
        "sessions-2024",
        "exploitation",
        "Combien de sessions, tous statuts confondus, dans les stations que le référentiel dit "
        "mises en service en 2024 ?",
        "3 115 (table coupée : 674)",
        (3115,),
    ),
    # Second tour : le tableau du premier est lui-même un extrait de 200 lignes sur 900.
    Question(
        "extrait-interventions",
        "interventions",
        "Dans ce tableau, combien d'interventions ont pour nature « écran illisible » ?",
        "152 (dans les 200 lignes gardées : 28)",
        (152,),
    ),
)
TEMOINS = (
    Question(
        "bornes-ccs-incident",
        "telemetrie",
        "Combien de bornes à prise CCS ont connu au moins un incident réseau ?",
        "59 (deux sources, mais aucune table coupée à lire)",
        (59,),
    ),
    Question(
        "stations-demontees",
        "interventions",
        "Combien d'interventions portent sur des stations que le référentiel dit démontées ?",
        "177 (deux sources entières)",
        (177,),
    ),
    Question(
        "sessions-juin",
        "exploitation",
        "Combien de sessions ont commencé en juin 2025, tous statuts confondus ?",
        "3 911 (une seule source, rien n'est coupé)",
        (3911,),
    ),
)
QUESTIONS = COUPEES + TEMOINS
AVANT = {"extrait-interventions": "Liste toutes les interventions de maintenance."}


def mesurer(sortie: Path, questions: tuple[Question, ...] = QUESTIONS) -> None:
    reglages = get_settings()
    orchestrateur = Orchestrator(
        settings=reglages,
        catalog=load_catalog(reglages.catalog_path),
        registry=Registry.load(reglages.models_registry_path),
    )

    def poser(q: Question) -> dict:
        fil = {
            "conversation_id": f"coupe-{uuid.uuid4().hex}",
            "source_de_travail": q.source or None,
        }
        if q.cle in AVANT:
            orchestrateur.ask(AVANT[q.cle], **fil)
        debut = time.monotonic()
        r = orchestrateur.ask(q.message, **fil)
        secondes = round(time.monotonic() - debut, 1)
        tableaux = "\n".join(a.data for a in r.artifacts if a.mime == "application/json")
        verdict, pourquoi = classer(q, r.error, r.answer, tableaux)
        return {
            "cle": q.cle,
            "message": q.message,
            "attendu": q.attendu,
            "verdict": verdict,
            "pourquoi": pourquoi,
            "erreur": r.error,
            "secondes": secondes,
            "reponse": r.answer,
            "tableaux": tableaux,
            "plan": r.plan.model_dump() if r.plan else None,
            "trace": [f"{s.node} : {s.detail}" for s in r.trace],
        }

    with ThreadPoolExecutor(3) as fils:
        releves = list(fils.map(poser, questions))
    sortie.write_text(json.dumps(releves, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in releves:
        print(f"{r['cle']} → {etat(r)} {r['pourquoi']}\n    {a_plat(r['reponse'])[:300]!r}")


def etat(r: dict) -> str:
    """Le verdict, précisé : « trompeuse », ou le verdict suivi de « annoncé partiel »."""
    if RESERVE in r["reponse"]:
        return f"{r['verdict']}, annoncé partiel"
    if r["verdict"] == "faux" and (PIED_DE_COUPE in r["reponse"] or r["cle"] in AVANT):
        return "trompeuse"
    return r["verdict"]


def decider(dossier: Path) -> None:
    lus = {
        (v, p): {
            r["cle"]: etat(r)
            for r in json.loads((dossier / f"{v}-{p}.json").read_text(encoding="utf-8"))
        }
        for v in "AB"
        for p in (1, 2)
    }
    print("| question | A1 | A2 | B1 | B2 |\n|---|---|---|---|---|")
    for q in QUESTIONS:
        print(f"| `{q.cle}` | " + " | ".join(lus[v, p][q.cle] for v in "AB" for p in (1, 2)) + " |")

    demontrees = sum(any(lus["A", p][q.cle] == "trompeuse" for p in (1, 2)) for q in COUPEES)
    trompeuses = sum(lus["B", p][q.cle] == "trompeuse" for q in COUPEES for p in (1, 2))
    perdus = sum(
        lus["A", p][q.cle] == "juste" and not lus["B", p][q.cle].startswith("juste")
        for q in TEMOINS
        for p in (1, 2)
    )
    accuses = sum("partiel" in lus["B", p][q.cle] for q in TEMOINS for p in (1, 2))
    a_tort = sum(e == "juste, annoncé partiel" for p in (1, 2) for e in lus["B", p].values())
    justes = [sum(e.startswith("juste") for p in (1, 2) for e in lus[v, p].values()) for v in "AB"]
    print(f"\nTrompeuses avec A : {demontrees} question(s) sur 7 (il en faut 3)")
    print(f"Trompeuses avec B : {trompeuses} réponse(s) sur 14 (il en faut 0)")
    print(f"Témoins : {perdus} perdu(s), {accuses} accusé(s) (il en faut 0 et 0)")
    print(f"Justes accusées à tort avec B : {a_tort} (1 au plus)")
    print(f"Justes, pour mémoire : A {justes[0]}, B {justes[1]} sur 20")
    if demontrees < 3:
        print("NON DÉMONTRÉ : le défaut ne s'est pas assez montré")
    elif trompeuses == perdus == accuses == 0 and a_tort <= 1:
        print("RÈGLE TENUE")
    else:
        print("RÈGLE NON TENUE : aucun gain annoncé")


def main() -> None:
    parseur = argparse.ArgumentParser(description=re.split(r"\n\n", __doc__)[0])
    parseur.add_argument("action", choices=("mesurer", "decider"))
    parseur.add_argument("dossier", nargs="?", type=Path, default=Path("var"))
    parseur.add_argument("--json", type=Path, default=Path("var/essai.json"))
    args = parseur.parse_args()
    mesurer(args.json) if args.action == "mesurer" else decider(args.dossier)


if __name__ == "__main__":
    main()

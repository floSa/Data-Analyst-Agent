"""Pose les mêmes 60 questions au même agent, avec un modèle ou un autre, et compare.

Les questions sont tirées au sort (graine fixe) dans les jeux déjà mesurés ; la règle de lecture est
écrite avant toute mesure dans docs/petit-ou-gros-modele.md. Le fournisseur n'est qu'une adresse, un
nom de modèle et le NOM de la variable d'environnement qui porte la clé :

    uv run python scripts/mesure_modeles.py tirer > scripts/questions_modeles.json
    uv run python scripts/mesure_modeles.py poser var/modeles/petit.jsonl \\
        --adresse http://127.0.0.1:8080/v1 --modele chat --cle-env CLE_SERVICE
    uv run python scripts/mesure_modeles.py poser var/modeles/enligne.jsonl \\
        --adresse https://openrouter.ai/api/v1 --modele <nom> --cle-env CLE_OPENROUTER \\
        --reflexion-par openrouter
    uv run python scripts/mesure_modeles.py comparer var/modeles/petit.jsonl var/modeles/gros.jsonl

Chaque réponse est écrite aussitôt, sur une ligne. La même commande reprend où elle s'est arrêtée.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import random
import re
import statistics
import sys
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

import mesure_questions_en_etapes as etapes
from decision_filtre import classe, ecart

from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.catalog import load_catalog
from data_analyst_agent.config import Settings
from data_analyst_agent.llm import build_model
from data_analyst_agent.orchestrator.graph import Orchestrator

GRAINE = 20261227
TIRAGE = Path(__file__).with_name("questions_modeles.json")
CATALOGUES = {
    "metier": "sources/metier/catalogue.yaml",
    "demo": "sources/demonstration/catalogue.yaml",
    "realiste": "tests/catalogues/realiste/catalogue.yaml",
}
# Genre : (combien de questions, jeux où tirer). « deux » se prend partout, par ses clés.
GENRES = {
    "comptages": (
        13,
        [
            "questions_objets:objets",
            "questions_objets:objetsdemo",
            "questions_objets_2:objets.metier",
            "questions_objets_2:objets.demo",
            "questions_objets_2:objets.realiste",
            "questions_dictionnaire_ventes:temoins",
        ],
    ),
    "nombre et montant": (8, []),
    "étapes": (
        13,
        [
            "questions_enchainees:enchainees",
            "questions_enchainees:enchainees-demo",
            "questions_nouvelles:nouvelles-etapes",
            "questions_inedites:inedites-etapes",
            "questions_inedites:inedites-etapes-demo",
            "mesure_questions_en_etapes:etapes",
        ],
    ),
    "durées": (
        13,
        [
            "questions_durees:durees",
            "questions_durees:durees-demo",
            "questions_durees:minutes-demo",
        ],
    ),
    "dictionnaire": (13, ["questions_dictionnaire_ventes:sommes"]),
}
# Toutes celles qui demandent à la fois un nombre de commandes et un montant : il n'y en a que huit.
NOMBRE_ET_MONTANT = {
    "questions_nouvelles:nouvelles-simples": ("commandes-annulees", "mars"),
    "questions_dictionnaire_ventes:sommes": (
        "rennes-les-deux",
        "avril-les-deux",
        "echappee-les-deux",
        "en-ligne-les-deux",
        "magasins-t1-les-deux",
        "charrette-les-deux",
    ),
}
# Elles demandent une seconde source : l'agent, lié à une seule, ne peut pas y répondre.
IMPOSSIBLES = {"fabrique-puis-vendu", "podium-puis-stock", "mois-de-stock"}
DE_BASE = dict(etapes.JEUX)
PANNE = re.compile(r"ModelAPIError|ModelHTTPError|Timeout|Connection error")
ESSAIS = 3  # une panne du serveur n'est pas une réponse : on repose, deux fois au plus


@cache
def jeu(nom: str) -> dict[str, etapes.Question]:
    """Les questions d'un jeu ; les scripts rangent les leurs dans ``etapes.JEUX`` à l'import."""
    module, lot = nom.split(":")
    etapes.JEUX = dict(DE_BASE)
    if module != etapes.__name__:
        importlib.import_module(module)
        # Deux scripts remplacent le dictionnaire au lieu de le compléter : on relit à neuf.
        importlib.reload(sys.modules[module])
    return {q.cle: q for q in etapes.JEUX[lot]}


def catalogue(nom: str) -> str:
    return "realiste" if "realiste" in nom else "demo" if nom.endswith("demo") else "metier"


def tirer() -> list[dict[str, str]]:
    hasard = random.Random(GRAINE)
    choisies = []
    deux = {(j, c) for j, cles in NOMBRE_ET_MONTANT.items() for c in cles}
    for genre, (combien, jeux) in GENRES.items():
        candidates = sorted(
            deux
            if not jeux
            else {
                (j, c)
                for j in jeux
                for c, q in jeu(j).items()
                if q.nombres
                and not any(etapes.AVEU in m for m in q.motifs)
                and c not in IMPOSSIBLES
                and (j, c) not in deux
            }
        )
        print(f"{genre} : {combien} sur {len(candidates)}", file=sys.stderr)
        for j, c in hasard.sample(candidates, combien):
            choisies.append({"genre": genre, "jeu": j, "cle": c, "message": jeu(j)[c].message})
    hasard.shuffle(choisies)  # les genres sont mêlés : une coupure n'en prive aucun
    return choisies


class Compteur(etapes.ModeleCompteur):
    """Compte aussi les jetons, et la plus grosse requête."""

    def __init__(self, modele) -> None:
        super().__init__(modele)
        self.lus = self.ecrits = self.plus_grosse = 0

    async def request(self, *args):
        reponse = await super().request(*args)
        self.lus += reponse.usage.input_tokens
        self.ecrits += reponse.usage.output_tokens
        self.plus_grosse = max(
            self.plus_grosse, reponse.usage.input_tokens + reponse.usage.output_tokens
        )
        return reponse


def modele(args: argparse.Namespace, reglages: Settings) -> Compteur:
    base = build_model(reglages)
    corps = {
        "gabarit": {"chat_template_kwargs": {"enable_thinking": args.penser}},
        "openrouter": {"reasoning": {"enabled": args.penser}},
        "rien": {},
    }[args.reflexion_par]
    base.settings["extra_body"] = corps
    if args.penalite is not None:
        base.settings["presence_penalty"] = args.penalite
    return Compteur(base)


def poser(args: argparse.Namespace) -> None:
    if not args.adresse.startswith(("http://127.0.0.1", "http://localhost", "https://")):
        sys.exit("Adresse en clair vers une autre machine : refusé, la clé circulerait lisible.")
    cle = os.environ.get(args.cle_env, "") if args.cle_env else ""
    if args.cle_env and not cle:
        sys.exit(f"La variable {args.cle_env} est vide.")
    args.releve.parent.mkdir(parents=True, exist_ok=True)
    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    if args.seulement:
        questions = [q for q in questions if q["cle"] in args.seulement]
    for q in questions:  # avant les fils : charger un jeu touche un dictionnaire partagé
        jeu(q["jeu"])
    faites = {(r["jeu"], r["cle"], r["passage"]) for r in lire(args.releve)}
    reste = [
        (q, passage)
        for passage in range(1, args.passages + 1)
        for q in questions
        if (q["jeu"], q["cle"], passage) not in faites
    ]
    print(f"{args.modele} : {len(reste)} à poser, {len(faites)} déjà faites", flush=True)
    fichier = args.releve.open("a", encoding="utf-8")

    def une(tache) -> None:
        q, passage = tache
        question = jeu(q["jeu"])[q["cle"]]
        reglages = Settings(
            llm_base_url=args.adresse,
            llm_model=args.modele,
            llm_api_key=cle,
            llm_thinking=args.penser,
            llm_timeout=args.attente,
            llm_max_tokens=args.jetons_ecrits,
            catalog_path=Path(CATALOGUES[catalogue(q["jeu"])]),
        )
        for essai in range(1, ESSAIS + 1):
            # Un agent neuf par question : aucun compteur partagé, aucune mémoire d'une autre.
            compteur = modele(args, reglages)
            agent = Orchestrator(
                settings=reglages,
                model=compteur,
                catalog=load_catalog(reglages.catalog_path),
                registry=Registry.load(reglages.models_registry_path),
            )
            depart = time.monotonic()
            r = agent.ask(
                question.message,
                conversation_id=f"modeles-{uuid.uuid4().hex}",
                source_de_travail=question.source,
            )
            secondes = time.monotonic() - depart
            trace = [f"{s.node} : {s.detail}" for s in r.trace]
            panne = bool(PANNE.search("\n".join([r.error or "", *trace])))
            if not panne:
                break
            time.sleep(5 * essai)
        tableaux = [a.data for a in r.artifacts if a.mime == "application/json"]
        verdict, pourquoi = etapes.classer(
            question, r.error, r.answer, "\n".join(tableaux), "\n".join(trace)
        )
        ligne = q | {
            "passage": passage,
            "modele": args.modele,
            "attendu": question.attendu,
            "verdict": verdict,
            "avertie": "Avertissement sur" in r.answer,
            "pourquoi": pourquoi,
            "secondes": round(secondes, 1),
            "appels": compteur.appels,
            "jetons_lus": compteur.lus,
            "jetons_ecrits": compteur.ecrits,
            "plus_grosse_requete": compteur.plus_grosse,
            "essais": essai,
            "panne": panne,
            "reponse": r.answer,
            "tableaux": tableaux,
            "trace": trace,
        }
        fichier.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        fichier.flush()
        os.fsync(fichier.fileno())
        print(f"{q['cle']}·{passage} {verdict} {pourquoi} ({secondes:.0f} s)", flush=True)

    with fichier, ThreadPoolExecutor(args.en_parallele) as places:
        for fait in [places.submit(une, tache) for tache in reste]:
            fait.result()


def lire(releve: Path) -> list[dict]:
    if not releve.exists():
        return []
    lignes = []
    for texte in releve.read_text(encoding="utf-8").splitlines():
        try:
            lignes.append(json.loads(texte))
        except json.JSONDecodeError:  # la dernière ligne, coupée par un arrêt brutal
            print(f"{releve.name} : une ligne coupée, ignorée", file=sys.stderr)
    return lignes


def comparer(args: argparse.Namespace) -> None:
    cotes = {"A": lire(args.a), "B": lire(args.b)}
    if args.passage:
        cotes = {v: [r for r in lot if r["passage"] == args.passage] for v, lot in cotes.items()}
    par_question: dict = defaultdict(lambda: {"A": [], "B": []})
    for version, lot in cotes.items():
        for r in lot:
            par_question[r["genre"], r["jeu"], r["cle"]][version].append(classe(r))
    communes = {k: q for k, q in par_question.items() if q["A"] and q["B"]}
    print(f"{len(communes)} questions posées aux deux ; A = {args.a.stem}, B = {args.b.stem}")
    for version, lot in cotes.items():
        lot = [r for r in lot if (r["genre"], r["jeu"], r["cle"]) in communes]
        comptes = Counter(classe(r) for r in lot)
        temps = sorted(r["secondes"] for r in lot if not r["panne"])
        p95 = temps[min(len(temps) - 1, int(0.95 * len(temps)))]
        print(
            f"{version} {len(lot)} réponses : {comptes['juste']} justes, {comptes['fausse']} "
            f"fausses sans avertissement, {comptes['avertie']} averties, "
            f"{comptes['ne sait pas']} sans réponse, dont {sum(r['panne'] for r in lot)} pannes ; "
            f"médiane {statistics.median(temps):.0f} s, p95 {p95:.0f} s ; "
            f"{statistics.mean(r['appels'] for r in lot):.1f} appels, "
            f"{statistics.mean(r['jetons_lus'] for r in lot):.0f} jetons lus, "
            f"{statistics.mean(r['jetons_ecrits'] for r in lot):.0f} écrits, "
            f"plus grosse requête {max(r['plus_grosse_requete'] for r in lot)}"
        )
        for genre in GENRES:
            vus = Counter(classe(r) for r in lot if r["genre"] == genre)
            print(f"    {genre:18} {vus['juste']}/{vus.total()} justes, {vus['fausse']} fausses")
    for quoi in ("juste", "fausse", "ne sait pas"):
        print(
            f"{quoi} : B - A = %+.1f points, de %+.1f à %+.1f" % ecart([*communes.values()], quoi)
        )
    justes_a = 100 * statistics.mean(q["A"].count("juste") / len(q["A"]) for q in communes.values())
    gain, bas, _ = ecart([*communes.values()], "juste")
    part = gain / (100 - justes_a) if justes_a < 100 else 0
    print(f"B répare, net, {part:.0%} de ce que A manque")
    if bas <= 0:
        print("VERDICT : non démontré, l'écart peut venir du hasard")
    elif part >= 0.5:
        print("VERDICT : oui, surtout le modèle")
    else:
        print("VERDICT : en partie seulement, le reste vient d'ailleurs")
    for (genre, _, cle), q in sorted(communes.items()):
        if q["A"] != q["B"] or {*q["A"]} != {"juste"}:
            a, b = (q[v].count("juste") / len(q[v]) for v in "AB")
            sens = "gagnée" if b > a else "perdue" if b < a else "égale"
            print(f"  {sens:7} {genre} {cle} : {', '.join(q['A'])} -> {', '.join(q['B'])}")


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    actions = parseur.add_subparsers(dest="action", required=True)
    actions.add_parser("tirer")
    p = actions.add_parser("poser")
    p.add_argument("releve", type=Path)
    p.add_argument("--adresse", required=True, help="adresse compatible OpenAI, finissant par /v1")
    p.add_argument("--modele", required=True)
    p.add_argument("--cle-env", default="", help="NOM de la variable qui porte la clé, pas la clé")
    p.add_argument("--reflexion-par", choices=("gabarit", "openrouter", "rien"), default="gabarit")
    p.add_argument("--penser", action="store_true", help="laisse le modèle réfléchir")
    p.add_argument("--penalite", type=float, help="presence_penalty ; sinon celle du serveur")
    p.add_argument("--passages", type=int, default=1)
    p.add_argument("--en-parallele", type=int, default=1)
    p.add_argument("--attente", type=float, default=600, help="secondes par appel au modèle")
    p.add_argument("--jetons-ecrits", type=int, default=4096)
    p.add_argument("--questions", type=Path, default=TIRAGE)
    p.add_argument("--seulement", nargs="*")
    p = actions.add_parser("comparer")
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path)
    p.add_argument("--passage", type=int, help="un seul passage ; sinon tous")
    args = parseur.parse_args()
    if args.action == "tirer":
        print("[\n" + ",\n".join(json.dumps(q, ensure_ascii=False) for q in tirer()) + "\n]")
    else:
        {"poser": poser, "comparer": comparer}[args.action](args)


if __name__ == "__main__":
    main()

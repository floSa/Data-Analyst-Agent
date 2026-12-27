"""Pose les mêmes 60 questions au même agent avec plusieurs modèles, et les compare.

Les questions sont tirées au sort (graine fixe) dans les jeux déjà mesurés ; la règle de lecture est
écrite avant toute mesure dans docs/petit-ou-gros-modele.md. Les modèles et leurs réglages sont dans
modeles_compares.json ; adresse et clé se donnent en paramètres, la clé par le NOM de sa variable.

    uv run python scripts/mesure_modeles.py tirer > scripts/questions_modeles.json
    uv run python scripts/mesure_modeles.py poser petit --adresse http://127.0.0.1:8080/v1 \\
        --cle-env CLE_SERVICE
    uv run python scripts/mesure_modeles.py offres
    uv run python scripts/mesure_modeles.py poser qwen3.8-27b --cle-env OPENROUTER_API_KEY \\
        --adresse https://openrouter.ai/api/v1 --en-parallele 3
    uv run python scripts/mesure_modeles.py comparer petit gemma-26b-local qwen3.8-27b

Chaque réponse est écrite aussitôt, sur une ligne. La même commande reprend où elle s'est arrêtée.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import math
import os
import random
import re
import statistics
import sys
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

import httpx
import mesure_questions_en_etapes as etapes
from decision_filtre import classe, ecart
from guichet import PLAFOND, Guichet, lire_la_cle
from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError

from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.catalog import load_catalog
from data_analyst_agent.config import Settings
from data_analyst_agent.llm import build_model
from data_analyst_agent.orchestrator.graph import Orchestrator

GRAINE = 20261227
TIRAGE = Path(__file__).with_name("questions_modeles.json")
FICHES = json.loads(Path(__file__).with_name("modeles_compares.json").read_text(encoding="utf-8"))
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
    """Compte aussi les jetons et la plus grosse requête ; en ligne, repose un appel refusé."""

    def __init__(self, modele, guichet: Guichet) -> None:
        super().__init__(modele)
        self.guichet = guichet
        self.lus = self.ecrits = self.plus_grosse = 0

    async def request(self, *args):
        for attente in (5, 15, 40, None):
            try:
                reponse = await super().request(*args)
                break
            except (ModelHTTPError, ModelAPIError) as erreur:
                passagere = getattr(erreur, "status_code", 0) in (0, 408, 429, 500, 502, 503, 529)
                code = getattr(erreur, "status_code", 0)
                if attente is None and (self.guichet.prix is None or code == 429):
                    # Serveur local tombé ou quota épuisé : rien n'est compté, on reprendra.
                    self.guichet.arret = self.guichet.arret or f"plus de réponse (code {code})"
                if self.guichet.arret or not passagere or attente is None:
                    raise
                await asyncio.sleep(attente)
        self.lus += reponse.usage.input_tokens
        self.ecrits += reponse.usage.output_tokens
        self.plus_grosse = max(
            self.plus_grosse, reponse.usage.input_tokens + reponse.usage.output_tokens
        )
        return reponse


def modele(fiche: dict, reglages: Settings, guichet: Guichet) -> Compteur:
    base = build_model(reglages)
    guichet.brancher(base.client._client)
    voulus = dict(fiche["reglages"])
    corps = {k: voulus.pop(k) for k in ("top_k", "min_p") if k in voulus}
    match fiche["reflexion_par"]:
        case "gabarit":
            corps["chat_template_kwargs"] = {"enable_thinking": False}
        case "openrouter":
            corps["reasoning"] = {"enabled": False}
        case "openrouter-basse":
            corps |= voulus  # la bibliothèque retire la température aux modèles qui réfléchissent
            voulus, corps["reasoning"] = {}, {"effort": "low"}
    if fiche.get("fournisseur"):
        corps["provider"] = {
            "only": [fiche["fournisseur"]],
            "quantizations": [fiche["precision"]],
            "allow_fallbacks": False,
            "data_collection": fiche.get("collecte", "deny"),
        }
        corps["usage"] = {"include": True}
    base.settings.update(voulus, extra_body=corps)
    return Compteur(base, guichet)


def heure_limite(texte: str | None) -> float:
    """La prochaine fois qu'il sera cette heure ; aucune question ne commence après."""
    if not texte:
        return math.inf
    maintenant = datetime.now()
    limite = datetime.combine(maintenant, datetime.strptime(texte, "%H:%M").time())
    return (limite if limite > maintenant else limite + timedelta(days=1)).timestamp()


def poser(args: argparse.Namespace) -> None:
    fiche = FICHES[args.nom]
    en_ligne = args.adresse.startswith("https://")
    if not en_ligne and not args.adresse.startswith(("http://127.0.0.1", "http://localhost")):
        sys.exit("Adresse en clair vers une autre machine : refusé, la clé circulerait lisible.")
    cle = os.environ.get(args.cle_env, "") if args.cle_env else ""
    if args.cle_env and not cle:
        sys.exit(f"La variable {args.cle_env} est vide.")
    if en_ligne and not (fiche.get("fournisseur") and fiche.get("precision") and fiche.get("prix")):
        sys.exit("Fournisseur, précision et prix doivent être écrits dans la fiche avant l'appel.")
    if max(args.passage or 0, args.passages) > fiche.get("passages", 2):
        sys.exit(f"{args.nom} : un seul passage prévu.")
    args.sortie.mkdir(parents=True, exist_ok=True)
    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    for q in questions:  # avant les fils : charger un jeu touche un dictionnaire partagé
        jeu(q["jeu"])
    releve = args.sortie / f"{args.nom}.jsonl"
    faites = {(r["jeu"], r["cle"], r["passage"]) for r in lire(releve)}
    reste = [
        (q, passage)
        for passage in ([args.passage] if args.passage else range(1, args.passages + 1))
        for q in questions
        if (q["jeu"], q["cle"], passage) not in faites
    ]
    print(f"{args.nom} : {len(reste)} à poser, {len(faites)} déjà faites", flush=True)
    if not reste:
        return
    credit, gratuites = lire_la_cle(args.adresse, cle) if en_ligne else (None, 0)
    if gratuit := fiche.get("gratuit"):
        if gratuites >= gratuit["par_jour"]:
            fiche = fiche | gratuit
        print(f"{gratuites} requêtes gratuites par jour : {fiche['modele']}", flush=True)
    deja = {r["fournisseur"] for r in lire(releve)}
    if deja - {fiche.get("fournisseur") or "local"}:
        sys.exit(f"{args.nom} : relevé commencé chez {deja}, un seul fournisseur par modèle.")
    guichet = Guichet(
        args.journal, fiche.get("prix"), credit, fiche.get("par_minute"), args.plafond
    )
    if en_ligne:
        print(
            f"crédit {credit:.3f} $, déjà {guichet.depense:.3f} $, plafond {guichet.plafond:.3f} $"
        )
    disponible = guichet.plafond - guichet.depense
    if not faites and en_ligne and disponible < fiche.get("reserve", 0):
        sys.exit(f"{args.nom} : {fiche['reserve']} $ d'avance exigés, il reste {disponible:.2f} $")
    fin = heure_limite(args.jusqu_a)
    fichier = releve.open("a", encoding="utf-8")

    def une(tache) -> None:
        q, passage = tache
        question = jeu(q["jeu"])[q["cle"]]
        reglages = Settings(
            llm_base_url=args.adresse,
            llm_model=fiche["modele"],
            llm_api_key=cle,
            llm_timeout=args.attente,
            llm_max_retries=0,  # les reprises se font dans Compteur, où elles se voient
            catalog_path=Path(CATALOGUES[catalogue(q["jeu"])]),
        )
        for essai in range(1, ESSAIS + 1):  # noqa: B007 — relu après la boucle
            if guichet.arret or time.time() >= fin:
                return
            # Un agent neuf par question : aucun compteur partagé, aucune mémoire d'une autre.
            compteur = modele(fiche, reglages, guichet)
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
            if guichet.arret:  # la réponse a été coupée par l'arrêt : elle ne compte pas
                return
            trace = [f"{s.node} : {s.detail}" for s in r.trace]
            panne = bool(PANNE.search("\n".join([r.error or "", *trace])))
            if not panne:
                break
        tableaux = [a.data for a in r.artifacts if a.mime == "application/json"]
        verdict, pourquoi = etapes.classer(
            question, r.error, r.answer, "\n".join(tableaux), "\n".join(trace)
        )
        prix = fiche.get("prix")
        ligne = q | {
            "passage": passage,
            "modele": fiche["modele"],
            "fournisseur": fiche.get("fournisseur") or "local",
            "precision": fiche.get("precision") or "Q4_K_M",
            "fournisseurs_vus": sorted(guichet.fournisseurs),
            "attendu": question.attendu,
            "verdict": verdict,
            "avertie": "Avertissement sur" in r.answer,
            "pourquoi": pourquoi,
            "secondes": round(secondes, 1),
            "appels": compteur.appels,
            "jetons_lus": compteur.lus,
            "jetons_ecrits": compteur.ecrits,
            "plus_grosse_requete": compteur.plus_grosse,
            # Au prix affiché ; le coût réel, cache compris, est dans depenses.jsonl.
            "cout_affiche": (compteur.lus * prix["entree"] + compteur.ecrits * prix["sortie"]) / 1e6
            if prix
            else 0,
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

    try:
        with fichier, ThreadPoolExecutor(args.en_parallele) as places:
            for fait in [places.submit(une, tache) for tache in reste]:
                fait.result()
    finally:
        guichet.fermer()
    if guichet.arret:
        sys.exit(f"ARRÊT : {guichet.arret}")


def offres(args: argparse.Namespace) -> None:
    """Fournisseurs, précisions et prix des modèles en ligne : à recopier dans les fiches."""
    for nom, fiche in FICHES.items():
        if "rang" in fiche:
            r = httpx.get(f"{args.adresse}/models/{fiche['modele']}/endpoints", timeout=20)
            for o in r.raise_for_status().json()["data"]["endpoints"]:
                entree, sortie = (1e6 * float(o["pricing"][k]) for k in ("prompt", "completion"))
                choisi = o["tag"].startswith(fiche["fournisseur"] or "?") and (
                    o["quantization"] == fiche["precision"]
                )
                manque = {"tools", "reasoning", *fiche["reglages"]} - {*o["supported_parameters"]}
                print(
                    f"{nom:20} {o['tag']:28} {o['quantization']:8} {entree:.3f} / {sortie:.3f} $ "
                    f"contexte {o['context_length']} ; ne règle pas : {sorted(manque)}"
                    f"{' ; CHOISI, fiche ' + str(fiche['prix']) if choisi else ''}"
                )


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


def signe(gagnees: int, perdues: int) -> float:
    """Test du signe exact, des deux côtés : la chance d'un tel partage si rien ne les sépare."""
    n = gagnees + perdues
    queue = sum(math.comb(n, k) for k in range(max(gagnees, perdues), n + 1)) / 2**n
    return min(1.0, 2 * queue)


def face_a_face(a: list[dict], b: list[dict]) -> tuple[list, list, list]:
    """Questions gagnées, perdues par b, et paires de classes ; mêmes passages des deux côtés."""
    communs = {r["passage"] for r in a} & {r["passage"] for r in b}
    paires: dict = defaultdict(lambda: {"A": [], "B": []})
    for version, lot in (("A", a), ("B", b)):
        for r in lot:
            if r["passage"] in communs:
                paires[r["jeu"], r["cle"]][version].append(classe(r))
    paires = {k: p for k, p in paires.items() if len(p["A"]) == len(p["B"])}
    justes = {k: [p[v].count("juste") for v in "AB"] for k, p in paires.items()}
    return (
        [k for k, (x, y) in justes.items() if y > x],
        [k for k, (x, y) in justes.items() if y < x],
        [*paires.values()],
    )


def comparer(args: argparse.Namespace) -> None:
    releves = {nom: lire(args.sortie / f"{nom}.jsonl") for nom in args.noms}
    reference, *autres = args.noms
    for nom, lot in releves.items():
        for passage in sorted({r["passage"] for r in lot}):
            du = [r for r in lot if r["passage"] == passage]
            vus = Counter(classe(r) for r in du)
            temps = sorted(r["secondes"] for r in du if not r["panne"]) or [0]
            print(
                f"{nom} ({du[0]['fournisseur']}, {du[0]['precision']}) passage {passage} : "
                f"{vus['juste']} justes sur {len(du)}, {vus['fausse']} fausses sans avertissement, "
                f"{vus['avertie']} averties, {vus['ne sait pas']} sans réponse dont "
                f"{sum(r['panne'] for r in du)} pannes ; médiane {statistics.median(temps):.0f} s, "
                f"p95 {temps[math.ceil(0.95 * len(temps)) - 1]:.0f} s ; "
                f"{sum(r['jetons_lus'] for r in du)} jetons lus, "
                f"{sum(r['jetons_ecrits'] for r in du)} écrits, "
                f"{sum(r['cout_affiche'] for r in du):.3f} $ au prix affiché ; "
                f"plus grosse requête {max(r['plus_grosse_requete'] for r in du)}"
            )
            genres = {g: [classe(r) for r in du if r["genre"] == g] for g in GENRES}
            print("   ", ", ".join(f"{g} {c.count('juste')}/{len(c)}" for g, c in genres.items()))

    print(f"\nContre {reference} :")
    chances = {}
    for nom in autres:
        gagnees, perdues, paires = face_a_face(releves[reference], releves[nom])
        if not paires:
            continue
        chances[nom] = signe(len(gagnees), len(perdues))
        justes, bas, haut = ecart(paires, "juste")
        fausses, *_ = ecart(paires, "fausse")
        manque = 100 - 100 * statistics.mean(p["A"].count("juste") / len(p["A"]) for p in paires)
        print(
            f"  {nom} : {len(gagnees)} gagnées, {len(perdues)} perdues sur {len(paires)} "
            f"(p = {chances[nom]:.4f}) ; justes {justes:+.1f} points, de {bas:+.1f} à {haut:+.1f}, "
            f"soit {justes / manque if manque else 0:.0%} de ce que {reference} manque ; "
            f"fausses {fausses:+.1f}"
        )
        print(
            "    gagnées :", *(c for _, c in gagnees), "\n    perdues :", *(c for _, c in perdues)
        )
    # Holm : la plus petite chance d'abord, comparée au seuil divisé par ce qu'il reste à juger.
    classes = sorted((n for n in chances if FICHES[n]["classe"]), key=chances.get)
    for rang, nom in enumerate(classes):
        if chances[nom] > 0.05 / (len(classes) - rang):
            print("  écart non démontré :", ", ".join(classes[rang:]))
            break
        print("  écart démontré :", nom)

    print("\nPar carte (fichier + contexte de 16 384 jetons + 1 Go de calcul) :")
    for carte in (8, 12, 16, 24):
        for nom, lot in releves.items():
            fiche = FICHES[nom]
            if fiche["classe"] and lot:
                place = fiche["fichier_go"] + fiche["contexte_go"] + 1
                if place <= carte and not any(place <= c < carte for c in (8, 12, 16)):
                    justes = sum(classe(r) == "juste" for r in lot) / len(lot)
                    print(f"  {carte} Go : {nom}, {place:.1f} Go, {justes:.0%} de justes")


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    actions = parseur.add_subparsers(dest="action", required=True)
    actions.add_parser("tirer")
    p = actions.add_parser("offres")
    p.add_argument("--adresse", default="https://openrouter.ai/api/v1")
    p = actions.add_parser("poser")
    p.add_argument("nom", choices=FICHES)
    p.add_argument("--adresse", required=True, help="adresse compatible OpenAI, finissant par /v1")
    p.add_argument("--cle-env", default="", help="NOM de la variable qui porte la clé, pas la clé")
    p.add_argument("--passages", type=int, default=1, help="poser les passages 1 à N")
    p.add_argument("--passage", type=int, help="poser ce seul passage")
    p.add_argument("--en-parallele", type=int, default=1)
    p.add_argument("--attente", type=float, default=600, help="secondes par appel au modèle")
    p.add_argument(
        "--plafond", type=float, default=PLAFOND, help="dollars, tout le journal compris"
    )
    p.add_argument("--journal", type=Path, default=Path("var/modeles/depenses.jsonl"))
    p.add_argument("--jusqu-a", help="HH:MM ; aucune question ne commence après")
    p.add_argument("--questions", type=Path, default=TIRAGE)
    p.add_argument("--sortie", type=Path, default=Path("var/modeles"))
    p = actions.add_parser("comparer")
    p.add_argument("noms", nargs="+", choices=FICHES, help="la référence d'abord")
    p.add_argument("--sortie", type=Path, default=Path("var/modeles"))
    args = parseur.parse_args()
    if args.action == "tirer":
        print("[\n" + ",\n".join(json.dumps(q, ensure_ascii=False) for q in tirer()) + "\n]")
    else:
        {"poser": poser, "offres": offres, "comparer": comparer}[args.action](args)


if __name__ == "__main__":
    main()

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

    uv run python scripts/mesure_modeles.py etat
    uv run python scripts/mesure_modeles.py rejuger

Chaque réponse est écrite aussitôt, sur une ligne, et chaque appel est gardé en entier dans
``echanges/<nom>.jsonl.gz``. La même commande reprend où elle s'est arrêtée. Une panne du
fournisseur va dans ``pannes/<nom>.jsonl`` : la question reste à faire.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import json
import math
import os
import random
import statistics
import subprocess
import sys
import threading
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
from guichet import (
    COMPTE,
    PLAFOND,
    Guichet,
    Suivi,
    ajouter,
    lire_echanges,
    lire_la_cle,
    lire_lignes,
    maintenant,
    reparer,
    verrouiller,
)
from pydantic_ai.exceptions import ModelAPIError

from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source
from data_analyst_agent.config import Settings
from data_analyst_agent.llm import build_model
from data_analyst_agent.orchestrator.context_budget import is_context_refusal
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
PAUSES = (5, 15, 40)  # secondes avant de refaire un appel que le fournisseur a raté
TOURS = 2  # une question en panne est reposée à la fin du passage, une fois
AGENT = ("src", "sources", "tests/catalogues", "models")
GELE = "979293b"  # l'agent mesuré : son code et ses sources ne changent pas pendant le comparatif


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
    """Compte aussi les jetons et la plus grosse requête ; refait un appel raté par le serveur."""

    def __init__(self, modele, suivi: Suivi, pauses: tuple) -> None:
        super().__init__(modele)
        self.suivi, self.pauses = suivi, pauses
        self.lus = self.ecrits = self.plus_grosse = 0

    async def request(self, *args):
        suivi, guichet = self.suivi, self.suivi.guichet
        for attente in (*self.pauses, None):
            try:
                reponse = await super().request(*args)
                if not suivi.defaut:
                    break
                erreur = ModelAPIError(self.model_name, suivi.defaut)
            except Exception as levee:
                erreur = levee
                suivi.sans_reponse(repr(levee.__cause__ or levee))
            # Contexte dépassé, outil mal appelé, réponse vide : c'est le modèle, pas une panne.
            if not guichet.arret and (not suivi.defaut or is_context_refusal(erreur)):
                raise erreur
            code = getattr(erreur, "status_code", 0)
            passagere = code in (0, 200, 408, 429, 500, 502, 503, 504, 524, 529)
            if guichet.arret or not passagere or attente is None:
                suivi.panne = suivi.panne or f"{code or 'sans code'} : {suivi.defaut}"
                if code == 429 and guichet.ecart:  # quota gratuit du jour épuisé
                    guichet.arret = guichet.arret or "quota du fournisseur épuisé (429)"
                raise erreur
            suivi.refaits += 1
            await asyncio.sleep(attente)
        self.lus += reponse.usage.input_tokens
        self.ecrits += reponse.usage.output_tokens
        self.plus_grosse = max(
            self.plus_grosse, reponse.usage.input_tokens + reponse.usage.output_tokens
        )
        return reponse


def modele(fiche: dict, reglages: Settings, suivi: Suivi, pauses: tuple = PAUSES) -> Compteur:
    base = build_model(reglages)
    suivi.brancher(base.client._client)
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
    return Compteur(base, suivi, pauses)


def heure_limite(texte: str | None) -> float:
    """La prochaine fois qu'il sera cette heure ; aucune question ne commence après."""
    if not texte:
        return math.inf
    maintenant = datetime.now()
    limite = datetime.combine(maintenant, datetime.strptime(texte, "%H:%M").time())
    return (limite if limite > maintenant else limite + timedelta(days=1)).timestamp()


def git(*mots: str) -> str:
    return subprocess.run(["git", *mots], capture_output=True, text=True, check=True).stdout.strip()


def empreinte(questions: list[dict]) -> dict[str, str]:
    """Ce qui a été mesuré : les questions avec leurs valeurs attendues, et le contenu des bases."""
    posees = [[q["jeu"], q["cle"], repr(jeu(q["jeu"])[q["cle"]])] for q in questions]
    bases = hashlib.sha256()
    for nom in sorted({catalogue(q["jeu"]) for q in questions}):
        for source in sorted(load_catalog(Path(CATALOGUES[nom])).sources, key=lambda s: s.name):
            if getattr(source, "path", None):
                bases.update(hashlib.sha256(Path(source.path).read_bytes()).digest())
                continue
            base = open_source(source)
            try:
                for table in (t.name for t in base.schema().tables):
                    sql = (
                        f"SELECT md5(string_agg(t::text, '|' ORDER BY t::text)) FROM \"{table}\" t"
                    )
                    bases.update(f"{table} {base.run(sql).rows}".encode())
            finally:
                base.close()
    return {
        "questions": hashlib.sha256(json.dumps(posees).encode()).hexdigest()[:16],
        "bases": bases.hexdigest()[:16],
    }


def second_refuse(nom: str, sortie: Path, combien: int) -> str:
    """Pourquoi ce modèle n'a pas droit au second passage ; vide s'il y a droit."""
    ecart = FICHES[nom].get("second_si_a")
    if ecart is None:
        return ""
    justes = {}
    for autre, fiche in FICHES.items():
        premier = [r for r in lire_lignes(sortie / f"{autre}.jsonl") if r["passage"] == 1]
        if autre != "petit" and fiche["classe"] and len(premier) == combien:
            justes[autre] = sum(classe(r) == "juste" for r in premier)
    if nom not in justes:
        return "premier passage incomplet"
    meilleur = max(justes, key=justes.get)
    if justes[meilleur] - justes[nom] <= ecart:
        return ""
    return (
        f"arrêté après un passage : {justes[nom]} justes, {justes[meilleur]} pour {meilleur}, "
        f"plus de {ecart} questions d'écart"
    )


def poser(args: argparse.Namespace) -> None:
    fiche = FICHES[args.nom]
    en_ligne = "prix" in fiche
    if not args.adresse.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        sys.exit("Adresse en clair vers une autre machine : refusé, la clé circulerait lisible.")
    if args.adresse.startswith("https://") and not en_ligne:
        sys.exit(f"{args.nom} est une fiche locale.")
    cle = os.environ.get(args.cle_env, "") if args.cle_env else ""
    if args.cle_env and not cle:
        sys.exit(f"La variable {args.cle_env} est vide.")
    if en_ligne and not (fiche.get("fournisseur") and fiche.get("precision") and fiche.get("prix")):
        sys.exit("Fournisseur, précision et prix doivent être écrits dans la fiche avant l'appel.")
    if git("status", "--porcelain", "--", *AGENT) or git("diff", "--name-only", GELE, "--", *AGENT):
        sys.exit(f"Le code de l'agent ou ses sources ont changé depuis {GELE} : mesure refusée.")
    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    for q in questions:  # avant les fils : charger un jeu touche un dictionnaire partagé
        jeu(q["jeu"])
    if (args.passage or args.passages) > 1 and (
        refus := second_refuse(args.nom, args.sortie, len(questions))
    ):
        sys.exit(f"{args.nom} : {refus}")
    releve = args.sortie / f"{args.nom}.jsonl"
    verrous = [verrouiller(args.sortie / "verrous" / args.nom, f"{args.nom} tourne déjà.")]
    pannes = args.sortie / "pannes" / f"{args.nom}.jsonl"
    pannes.parent.mkdir(exist_ok=True)
    reparer(releve)
    reparer(pannes)

    credit, gratuites = lire_la_cle(args.adresse, cle) if en_ligne else (None, 0)
    if gratuit := fiche.get("gratuit"):
        if gratuites >= gratuit["par_jour"]:
            fiche = fiche | gratuit
        elif args.gratuit_seulement:
            sys.exit(f"{gratuites} requêtes gratuites par jour : pas assez, rien n'est posé.")
        print(f"{gratuites} requêtes gratuites par jour : {fiche['modele']}", flush=True)
    if en_ligne and any(fiche["prix"].values()):
        # Avant de lire la dépense : deux modèles payants à la fois ne se verraient pas.
        verrous.append(verrouiller(args.journal.parent / "verrous" / "payant", "Un payant tourne."))
    deja = {r["fournisseur"] for r in lire_lignes(releve)}
    if deja - {fiche.get("fournisseur") or "local"}:
        sys.exit(f"{args.nom} : relevé commencé chez {deja}, un seul fournisseur par modèle.")
    guichet = Guichet(
        args.journal,
        fiche.get("prix"),
        credit,
        fiche.get("par_minute"),
        args.plafond,
        args.sortie / "echanges" / f"{args.nom}.jsonl.gz",
    )
    if en_ligne:
        print(
            f"crédit {credit:.3f} $, déjà {guichet.depense:.3f} $, plafond {guichet.plafond:.3f} $"
        )
    fin = heure_limite(args.jusqu_a)
    attente = args.attente or (180 if en_ligne else 600)
    commun = {
        "commit": git("rev-parse", "--short", "HEAD"),
        "modifie": bool(git("status", "--porcelain")),
        "empreinte": empreinte(questions),
    }

    def une(tache) -> None:
        q, passage = tache
        if guichet.arret or time.time() >= fin:
            return
        question = jeu(q["jeu"])[q["cle"]]
        reglages = Settings(
            llm_base_url=args.adresse,
            llm_model=fiche["modele"],
            llm_api_key=cle,
            llm_timeout=attente,
            llm_max_retries=0,  # les reprises se font dans Compteur, où elles se voient
            catalog_path=Path(CATALOGUES[catalogue(q["jeu"])]),
        )
        # Un agent neuf par question : aucun compteur partagé, aucune mémoire d'une autre.
        essai = uuid.uuid4().hex[:12]  # relie la ligne du relevé à ses appels gardés
        quoi = {"nom": args.nom, "jeu": q["jeu"], "cle": q["cle"], "passage": passage}
        suivi = Suivi(guichet, **quoi, essai=essai)
        compteur = modele(fiche, reglages, suivi, tuple(args.pauses))
        agent = Orchestrator(
            settings=reglages,
            model=compteur,
            catalog=load_catalog(reglages.catalog_path),
            registry=Registry.load(reglages.models_registry_path),
        )
        debut, depart = maintenant(), time.monotonic()
        r = agent.ask(
            question.message,
            conversation_id=f"modeles-{uuid.uuid4().hex}",
            source_de_travail=question.source,
        )
        secondes = time.monotonic() - depart
        trace = [f"{s.node} : {s.detail}" for s in r.trace]
        tableaux = [a.data for a in r.artifacts if a.mime == "application/json"]
        verdict, pourquoi = etapes.classer(
            question, r.error, r.answer, "\n".join(tableaux), "\n".join(trace)
        )
        prix = fiche.get("prix")
        ligne = (
            q
            | {
                "passage": passage,
                "essai": essai,
                "debut": debut,
                "fin": maintenant(),
                "modele": fiche["modele"],
                "version": [*sorted(suivi.versions), *fiche.get("fichier", [])],
                "fournisseur": fiche.get("fournisseur") or "local",
                "fournisseurs_vus": sorted(suivi.fournisseurs),
                "precision": fiche.get("precision") or "Q4_K_M",
                "reglages": suivi.reglages,
                "attendu": question.attendu,
                "verdict": verdict,
                "avertie": "Avertissement sur" in r.answer,
                "pourquoi": pourquoi,
                "erreur": r.error,
                "secondes": round(secondes, 1),
                "appels": compteur.appels - suivi.refaits,
                "appels_refaits": suivi.refaits,
                "coupee": suivi.coupee,
                "jetons_lus": compteur.lus,
                "jetons_ecrits": compteur.ecrits,
                "plus_grosse_requete": compteur.plus_grosse,
                "cout_reel": suivi.cout,
                "cout_affiche": (compteur.lus * prix["entree"] + compteur.ecrits * prix["sortie"])
                / 1e6
                if prix
                else 0,
                "reponse": r.answer,
                "tableaux": tableaux,
                "trace": trace,
            }
            | commun
        )
        # L'agent peut finir malgré un appel raté en route : sa réponse en est faussée quand même.
        panne = suivi.panne or guichet.arret
        if panne:
            ligne = {"panne": panne} | ligne
        with ecriture:
            texte = COMPTE.sub("user_...", json.dumps(ligne, ensure_ascii=False)) + "\n"
            ajouter(pannes if panne else releve, texte.encode())
        if suivi.panne or not guichet.arret:
            guichet.compter(bool(suivi.panne))
        bilan = f"PANNE {panne[:150]}" if panne else f"{verdict} {pourquoi}"
        print(f"{q['cle']}·{passage} {bilan} ({secondes:.0f} s)", flush=True)

    ecriture = threading.Lock()
    for _ in range(TOURS):
        faites = {(r["jeu"], r["cle"], r["passage"]) for r in lire_lignes(releve)}
        reste = [
            (q, passage)
            for passage in ([args.passage] if args.passage else range(1, args.passages + 1))
            for q in questions
            if (q["jeu"], q["cle"], passage) not in faites
        ]
        print(f"{args.nom} : {len(reste)} à poser, {len(faites)} déjà faites", flush=True)
        if not reste or guichet.arret or time.time() >= fin:
            break
        with ThreadPoolExecutor(args.en_parallele) as places:
            for fait in [places.submit(une, tache) for tache in reste]:
                fait.result()
    if guichet.arret:
        sys.exit(f"ARRÊT : {guichet.arret}")


def etat(args: argparse.Namespace) -> None:
    """Où en est chaque modèle, et la commande pour reprendre."""
    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    depenses = lire_lignes(args.journal)
    for d in depenses:  # l'ancien journal ne disait que le modèle ; il n'y avait qu'un passage
        noms = [n for n, f in FICHES.items() if (d.get("modele") or "").startswith(f["modele"])]
        d.setdefault("nom", noms[0] if noms else "?")
        d.setdefault("passage", 1)
    for nom in FICHES:
        faites = lire_lignes(args.sortie / f"{nom}.jsonl")
        ratees = lire_lignes(args.sortie / "pannes" / f"{nom}.jsonl")
        for passage in (1, 2):
            du = {(r["jeu"], r["cle"]) for r in faites if r["passage"] == passage}
            panne = {(r["jeu"], r["cle"]) for r in ratees if r["passage"] == passage} - du
            cout = sum(
                d["cout"] for d in depenses if (d.get("nom"), d.get("passage")) == (nom, passage)
            )
            trace = (
                ""
                if all("debut" in r for r in faites if r["passage"] == passage)
                else (" ; sans trace complète")
            )
            refus = second_refuse(nom, args.sortie, len(questions)) if passage == 2 else ""
            suite = refus or f"bash scripts/mesurer_modeles.sh reprendre {nom} {passage}"
            print(
                f"{nom:24} passage {passage} : {len(du):2} faites, {len(questions) - len(du):2} à "
                f"faire dont {len(panne)} en panne, {cout:.3f} ${trace}"
                f"{' ; ' + suite if len(du) < len(questions) else ''}"
            )
    total = sum(d["cout"] for d in depenses)
    print(f"dépensé en tout {total:.3f} $ sur {PLAFOND} $")


def rejuger(args: argparse.Namespace) -> None:
    """Recalcule les verdicts depuis les réponses gardées, sans aucun appel."""
    for nom in FICHES:
        releve = args.sortie / f"{nom}.jsonl"
        lignes, changes = lire_lignes(releve), 0
        for r in lignes:
            ancien = (
                r["pourquoi"].removeprefix("erreur : ") if "erreur : " in r["pourquoi"] else None
            )
            neuf = etapes.classer(
                jeu(r["jeu"])[r["cle"]],
                r.get("erreur", ancien),
                r["reponse"],
                "\n".join(r["tableaux"]),
                "\n".join(r["trace"]),
            )
            if neuf != (r["verdict"], r["pourquoi"]):
                changes += 1
                print(f"  {nom} {r['cle']}·{r['passage']} : {r['verdict']} -> {neuf[0]} {neuf[1]}")
                r["verdict"], r["pourquoi"] = neuf
        if lignes:
            print(f"{nom} : {len(lignes)} réponses rejugées, {changes} verdict(s) changé(s)")
        if changes and args.ecrire:
            neuf = releve.with_suffix(".neuf")
            neuf.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in lignes), encoding="utf-8"
            )
            neuf.replace(releve)


def verifier(args: argparse.Namespace) -> None:
    """Relevés sans doublon, réponses du bon fournisseur, traces complètes et lisibles."""
    for nom in FICHES:
        lignes = lire_lignes(args.sortie / f"{nom}.jsonl")
        if not lignes:
            continue
        vues = Counter((r["jeu"], r["cle"], r["passage"]) for r in lignes)
        gardes = Counter(
            e["essai"] for e in lire_echanges(args.sortie / "echanges" / f"{nom}.jsonl.gz")[0]
        )
        tracees = [r for r in lignes if "debut" in r]
        courtes = [
            r["cle"] for r in tracees if gardes[r["essai"]] != r["appels"] + r["appels_refaits"]
        ]
        print(
            f"{nom} : {len(lignes)} lignes, {sum(n > 1 for n in vues.values())} doublon(s), "
            f"{len(tracees)} tracées, {len(courtes)} à la trace incomplète {courtes[:5]}, "
            f"{sum(r['coupee'] for r in tracees)} coupée(s) ; fournisseurs vus "
            f"{sorted({f for r in tracees for f in r['fournisseurs_vus']})}, versions "
            f"{sorted({v for r in tracees for v in r['version']})}, empreintes "
            f"{sorted({str(r['empreinte']) for r in tracees})}"
        )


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


def vitesse(appels: list[dict], en_ligne: bool) -> str:
    """La vitesse d'un passage, d'après ses appels gardés ; une réponse en erreur ne compte pas."""
    bons = [a for a in appels if a["code"] == 200 and a.get("ecrits")]
    if not bons:
        return "vitesse : pas de trace"
    questions = len({a["essai"] for a in bons})
    texte = (
        f"médiane {statistics.median(a['secondes'] for a in bons):.1f} s par appel, "
        f"{len(bons) / questions:.1f} appels par question"
    )
    if en_ligne:
        debit = sum(a["ecrits"] for a in bons) / sum(a["secondes"] for a in bons)
        return (
            f"{texte}, {debit:.0f} jetons écrits par seconde, attente comprise "
            "(vitesse du fournisseur, pas celle de votre carte)"
        )
    temps = [a["reponse"]["timings"] for a in bons if "timings" in a["reponse"]]
    if not temps:
        return texte
    lus, ecrits = (
        1000 * sum(t[f"{quoi}_n"] for t in temps) / sum(t[f"{quoi}_ms"] for t in temps)
        for quoi in ("prompt", "predicted")
    )
    return f"{texte}, {lus:.0f} jetons lus et {ecrits:.0f} écrits par seconde sur cette machine"


def comparer(args: argparse.Namespace) -> None:
    releves = {nom: lire_lignes(args.sortie / f"{nom}.jsonl") for nom in args.noms}
    reference, *autres = args.noms
    for nom, lot in releves.items():
        echanges, _ = lire_echanges(args.sortie / "echanges" / f"{nom}.jsonl.gz")
        for passage in sorted({r["passage"] for r in lot}):
            du = [r for r in lot if r["passage"] == passage]
            vus = Counter(classe(r) for r in du)
            temps = sorted(r["secondes"] for r in du)
            print(
                f"{nom} ({du[0]['fournisseur']}, {du[0]['precision']}) passage {passage} : "
                f"{vus['juste']} justes sur {len(du)}, {vus['fausse']} fausses sans avertissement, "
                f"{vus['avertie']} averties, {vus['ne sait pas']} sans réponse ; "
                f"médiane {statistics.median(temps):.0f} s, "
                f"p95 {temps[math.ceil(0.95 * len(temps)) - 1]:.0f} s ; "
                f"{sum(r['jetons_lus'] for r in du)} jetons lus, "
                f"{sum(r['jetons_ecrits'] for r in du)} écrits, "
                f"{sum(r.get('cout_reel', r['cout_affiche']) for r in du):.3f} $ ; "
                f"plus grosse requête {max(r['plus_grosse_requete'] for r in du)}"
            )
            gardes = {r.get("essai") for r in du}
            print(
                "   ", vitesse([a for a in echanges if a["essai"] in gardes], "prix" in FICHES[nom])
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
    p.add_argument("--attente", type=float, help="secondes par appel : 180 en ligne, 600 en local")
    p.add_argument("--pauses", type=float, nargs="*", default=PAUSES)
    p.add_argument("--gratuit-seulement", action="store_true", help="jamais la version payante")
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
    for nom in ("etat", "rejuger", "verifier"):
        p = actions.add_parser(nom)
        p.add_argument("--sortie", type=Path, default=Path("var/modeles"))
        p.add_argument("--journal", type=Path, default=Path("var/modeles/depenses.jsonl"))
        p.add_argument("--questions", type=Path, default=TIRAGE)
        p.add_argument(
            "--ecrire", action="store_true", help="rejuger : garder les nouveaux verdicts"
        )
    args = parseur.parse_args()
    if args.action == "tirer":
        print("[\n" + ",\n".join(json.dumps(q, ensure_ascii=False) for q in tirer()) + "\n]")
    else:
        globals()[args.action](args)


if __name__ == "__main__":
    main()

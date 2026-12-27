"""Ce qui part vers un modèle et ce que cela coûte, contrôlé à chaque requête HTTP.

Avant l'envoi : rien de personnel dans le corps ni les en-têtes, et le pire coût possible doit tenir
dans le budget. Après : le coût réel renvoyé par le fournisseur s'ajoute à un journal commun à tous
les modèles, et l'échange entier (requête, réponse brute) est gardé, compressé. Le ``Guichet`` sert
tout un passage ; chaque question a son ``Suivi``. La clé n'est jamais écrite.
"""

import asyncio
import fcntl
import getpass
import gzip
import json
import os
import re
import socket
import subprocess
import threading
import time
import zlib
from datetime import datetime
from pathlib import Path

import httpx

PLAFOND = 3.09  # dollars, tout le journal compris : 0,09 déjà dépensés, 3,00 pour la suite
PANNES_DE_SUITE = 5
# Le serveur rend une erreur, mais c'est le modèle qui a mal écrit son appel d'outil.
FAUTE_DU_MODELE = re.compile(
    r"tool_use_failed|failed to parse (the )?(tool|input)|invalid tool.?call", re.I
)
COMPTE = re.compile(r"\buser_[A-Za-z0-9]{16,}")  # l'identifiant du compte, dans certaines erreurs


class Refus(Exception):
    """L'envoi n'a pas lieu."""


def _git(cle: str) -> str:
    return subprocess.run(["git", "config", cle], capture_output=True, text=True).stdout.strip()


def motif_personnel() -> re.Pattern:
    mots = {getpass.getuser(), socket.gethostname(), _git("user.name"), _git("user.email")}
    mots |= {"mes_projets", *_git("user.email").split("@")[:1]}
    mots = "|".join(re.escape(m) for m in mots if len(m) > 2)
    return re.compile(
        rf"\b({mots})\b|/home/|/mnt/|/Users/|\\\\wsl|[\w.+-]+@[\w-]+\.[a-z]{{2,}}", re.I
    )


def maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def ajouter(fichier: Path, donnees: bytes) -> None:
    """Ajoute d'un seul geste, et attend que le disque l'ait."""
    with fichier.open("ab") as ouvert:
        ouvert.write(donnees)
        ouvert.flush()
        os.fsync(ouvert.fileno())


def verrouiller(chemin: Path, pourquoi: str):
    """Un verrou tenu jusqu'à la fin du processus, même tué : le système le rend."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fichier = chemin.open("w")
    try:
        fcntl.flock(fichier, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(pourquoi) from None
    return fichier


def lire_lignes(chemin: Path) -> list[dict]:
    """Les lignes JSON entières ; une ligne coupée par un arrêt brutal est ignorée."""
    lignes = []
    for texte in chemin.read_text(encoding="utf-8").splitlines() if chemin.exists() else []:
        try:
            lignes.append(json.loads(texte))
        except json.JSONDecodeError:
            continue
    return lignes


def lire_echanges(chemin: Path) -> tuple[list[dict], int]:
    """Les échanges entiers, et la place qu'ils tiennent : un bloc coupé est laissé de côté."""
    brut, echanges, place = chemin.read_bytes() if chemin.exists() else b"", [], 0
    while place < len(brut):
        bloc = zlib.decompressobj(31)
        try:
            texte = bloc.decompress(brut[place:])
        except zlib.error:
            break
        if not bloc.eof:
            break
        echanges.append(json.loads(texte))
        place = len(brut) - len(bloc.unused_data)
    return echanges, place


def reparer(chemin: Path) -> None:
    """Avant d'ajouter : retire la fin à moitié écrite, qui rendrait la suite illisible."""
    if not chemin.exists():
        return
    if chemin.suffix == ".gz":
        place = lire_echanges(chemin)[1]
    else:
        place = chemin.read_bytes().rfind(b"\n") + 1
    if place < chemin.stat().st_size:
        os.truncate(chemin, place)


class Guichet:
    def __init__(
        self,
        journal: Path,
        prix: dict | None,
        credit: float | None,
        par_minute: int | None = None,
        plafond: float = PLAFOND,
        echanges: Path | None = None,
    ) -> None:
        """``prix`` en dollars par million de jetons ; absent, le modèle est local et gratuit."""
        self.journal, self.prix, self.echanges = journal, prix, echanges
        self.ecart = 60 / par_minute * 1.03 if par_minute else 0  # secondes entre deux envois
        self.prochain = 0.0
        self.personnel = motif_personnel()
        self.verrou = threading.Lock()
        self.reserves: dict[int, float] = {}
        self.arret = ""
        self.pannes_de_suite = 0
        self.depense = sum(ligne["cout"] for ligne in lire_lignes(journal))
        self.plafond = plafond if credit is None else min(plafond, self.depense + credit)
        if echanges:
            echanges.parent.mkdir(parents=True, exist_ok=True)
            reparer(echanges)

    def compter(self, panne: bool) -> None:
        """Une question finie ; cinq pannes de suite arrêtent le modèle."""
        with self.verrou:
            self.pannes_de_suite = self.pannes_de_suite + 1 if panne else 0
            if self.pannes_de_suite >= PANNES_DE_SUITE:
                self.arret = self.arret or f"{PANNES_DE_SUITE} pannes de suite"

    def refuser(self, pourquoi: str) -> None:
        self.arret = self.arret or pourquoi
        raise Refus(pourquoi)

    def reserver(self, requete: httpx.Request, corps: str, lu: dict) -> None:
        if self.prix is None:
            return
        ecrits = lu.get("max_completion_tokens") or lu["max_tokens"]
        pire = (len(corps) / 2.5 * self.prix["entree"] + ecrits * self.prix["sortie"]) / 1e6
        with self.verrou:
            if self.depense + sum(self.reserves.values()) + pire <= self.plafond:
                self.reserves[id(requete)] = pire
                return
        self.refuser(f"budget : {self.depense:.3f} $ dépensés, plafond {self.plafond:.3f} $")

    def regler(
        self, requete: httpx.Request, cout: float | None, gratuit: bool, note: dict
    ) -> float:
        """Rend la réserve et inscrit le coût ; inconnu, le pire est compté."""
        if self.prix is None:
            return 0.0
        with self.verrou:
            pire = self.reserves.pop(id(requete), 0.0)
            if cout is None and gratuit:
                return 0.0
            ligne = note | {"cout": pire if cout is None else cout, "estime": cout is None}
            self.depense += ligne["cout"]
            # Le saut de ligne d'avant isole une ligne qu'une coupure aurait laissée en suspens.
            ajouter(self.journal, f"\n{json.dumps(ligne)}\n".encode())
            return ligne["cout"]


class Suivi:
    """Les appels d'UNE question : trace, coût réel, fournisseurs, reprises, pannes."""

    def __init__(self, guichet: Guichet, **quoi) -> None:
        self.guichet, self.quoi = guichet, quoi
        self.numero = self.refaits = 0
        self.cout = 0.0
        self.fournisseurs: set[str] = set()
        self.versions: set[str] = set()
        self.reglages: dict = {}
        self.coupee = False
        self.panne = ""  # ce que le fournisseur a raté, jamais ce que le modèle a raté
        self.defaut = ""  # une erreur du fournisseur, y compris glissée dans une réponse 200
        self.faute = False  # une erreur rendue par le serveur, mais due au modèle
        self.en_cours: dict | None = None

    def brancher(self, client: httpx.AsyncClient) -> None:
        client.event_hooks["request"].append(self.avant)
        client.event_hooks["response"].append(self.apres)

    async def avant(self, requete: httpx.Request) -> None:
        g = self.guichet
        if g.arret:
            raise Refus(g.arret)
        corps = requete.content.decode()
        lu = json.loads(corps)
        # Les accents partent codés : on relit aussi le texte tel que le modèle le verra.
        envoye = corps + json.dumps(lu, ensure_ascii=False)
        envoye += "".join(f"\n{n}: {v}" for n, v in requete.headers.items() if n != "authorization")
        if vu := g.personnel.search(envoye):
            autour = envoye[max(0, vu.start() - 40) : vu.end() + 40]
            g.refuser(f"donnée personnelle dans la requête : « {autour} »")
        if g.ecart:
            with g.verrou:
                quand = max(time.monotonic(), g.prochain)
                g.prochain = quand + g.ecart
            await asyncio.sleep(quand - time.monotonic())
        g.reserver(requete, corps, lu)
        self.numero += 1
        self.defaut, self.faute = "", False
        self.reglages = {k: v for k, v in lu.items() if k not in ("messages", "tools")}
        self.en_cours = {
            "http": requete,
            "depart": time.monotonic(),
            "trace": {"heure": maintenant(), "requete": lu},
        }

    async def apres(self, reponse: httpx.Response) -> None:
        await reponse.aread()  # une coupure ici remonte à Compteur, qui appelle sans_reponse
        try:
            lu = reponse.json()
        except ValueError:
            lu = {}
        lu = lu if isinstance(lu, dict) else {}
        fins = {c.get("finish_reason") for c in lu.get("choices") or []}
        erreur = reponse.is_error or "error" in lu or "error" in fins or not lu
        self.faute = bool(erreur and FAUTE_DU_MODELE.search(reponse.text))
        self.defaut = (
            (reponse.text[:300] or "réponse illisible") if erreur and not self.faute else ""
        )
        self.coupee |= "length" in fins
        if lu.get("provider"):
            self.fournisseurs.add(lu["provider"])
        if lu.get("model"):
            self.versions.add(lu["model"])
        usage = lu.get("usage") or {}
        cout = usage.get("cost")
        note = {
            "modele": lu.get("model"),
            "fournisseur": lu.get("provider"),
            "generation": lu.get("id"),
            "fin": sorted(map(str, fins)),
            "lus": usage.get("prompt_tokens"),
            "en_cache": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
            "ecrits": usage.get("completion_tokens"),
            "reflexion": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        }
        resultat = {"code": reponse.status_code, "reponse": lu or reponse.text}
        self._finir(resultat, cout, erreur, note)
        if cout is None and not erreur and self.guichet.prix is not None:
            self.guichet.arret = "le fournisseur n'a pas renvoyé le coût : pire coût compté"

    def sans_reponse(self, erreur: str) -> None:
        """Délai dépassé ou coupure : l'appel a pu être facturé, le pire coût est compté."""
        if self.en_cours:
            self.defaut = erreur
            self._finir({"code": None, "erreur": erreur}, None, False, {})

    def _finir(self, resultat: dict, cout: float | None, gratuit: bool, note: dict) -> None:
        en_cours, self.en_cours = self.en_cours, None
        g, quoi = self.guichet, self.quoi | {"appel": self.numero}
        paye = g.regler(en_cours["http"], cout, gratuit, quoi | note)
        self.cout += paye
        if g.echanges:
            duree = round(time.monotonic() - en_cours["depart"], 3)
            ligne = quoi | en_cours["trace"] | resultat | note | {"cout": paye, "secondes": duree}
            texte = COMPTE.sub("user_...", json.dumps(ligne, ensure_ascii=False)) + "\n"
            with g.verrou:
                ajouter(g.echanges, gzip.compress(texte.encode()))


def lire_la_cle(adresse: str, cle: str) -> tuple[float, int]:
    """Ce que la clé peut encore dépenser, et ses requêtes gratuites par jour (0 si illisible)."""
    entete = {"Authorization": f"Bearer {cle}"}
    r = httpx.get(f"{adresse}/key", headers=entete, timeout=20)
    donnees = r.json()["data"] if r.is_success else {}
    restes = [donnees["limit_remaining"]] if donnees.get("limit_remaining") is not None else []
    r = httpx.get(f"{adresse}/credits", headers=entete, timeout=20)
    if r.is_success:
        restes.append(r.json()["data"]["total_credits"] - r.json()["data"]["total_usage"])
    if not restes:
        raise SystemExit("Crédit restant illisible avec cette clé : aucun appel.")
    return max(0.0, min(restes)), requetes_gratuites(donnees.get("free_model_daily_requests"))


def requetes_gratuites(valeur) -> int:
    """La limite du jour, donnée seule ou dans un objet ; dans le doute 0, donc version payante."""
    if isinstance(valeur, dict):
        valeur = valeur.get("limit")
    return int(valeur) if isinstance(valeur, int | float) else 0

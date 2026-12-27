"""Ce qui part vers un modèle et ce que cela coûte, contrôlé à chaque requête HTTP.

Avant l'envoi : rien de personnel dans le corps ni les en-têtes, et le pire coût possible doit tenir
dans le budget. Après : le coût réel renvoyé par le fournisseur s'ajoute à un journal commun à tous
les modèles. La clé n'est jamais écrite.
"""

import asyncio
import getpass
import json
import os
import re
import socket
import subprocess
import threading
import time
from collections import Counter
from pathlib import Path

import httpx

PLAFOND = 3.00  # dollars, tous modèles et tous passages compris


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


class Guichet:
    def __init__(
        self,
        journal: Path,
        prix: dict | None,
        credit: float | None,
        par_minute: int | None = None,
        plafond: float = PLAFOND,
    ) -> None:
        """``prix`` en dollars par million de jetons ; absent, le modèle est local et gratuit."""
        self.journal, self.prix = journal, prix
        self.ecart = 60 / par_minute * 1.03 if par_minute else 0  # secondes entre deux envois
        self.prochain = 0.0
        self.personnel = motif_personnel()
        self.verrou = threading.Lock()
        self.reserves: dict[int, float] = {}
        self.arret = ""
        self.fournisseurs: Counter = Counter()
        self.depense = self.deja_depense()
        self.plafond = plafond if credit is None else min(plafond, self.depense + credit)

    def deja_depense(self) -> float:
        if not self.journal.exists():
            return 0.0
        return sum(json.loads(x)["cout"] for x in self.journal.read_text().splitlines() if x)

    def brancher(self, client: httpx.AsyncClient) -> None:
        client.event_hooks["request"].append(self.avant)
        client.event_hooks["response"].append(self.apres)

    def _refuser(self, pourquoi: str) -> None:
        self.arret = self.arret or pourquoi
        raise Refus(pourquoi)

    async def avant(self, requete: httpx.Request) -> None:
        if self.arret:
            raise Refus(self.arret)
        corps = requete.content.decode()
        envoye = corps + "".join(
            f"\n{n}: {v}" for n, v in requete.headers.items() if n != "authorization"
        )
        # Les accents partent en \\uXXXX : on relit le texte tel que le modèle le verra.
        envoye += json.dumps(json.loads(corps), ensure_ascii=False) if corps else ""
        if vu := self.personnel.search(envoye):
            autour = envoye[max(0, vu.start() - 40) : vu.end() + 40]
            self._refuser(f"donnée personnelle dans la requête : « {autour} »")
        if self.ecart:
            with self.verrou:
                quand = max(time.monotonic(), self.prochain)
                self.prochain = quand + self.ecart
            await asyncio.sleep(quand - time.monotonic())
        if self.prix is None:
            return
        ecrits = json.loads(corps).get("max_completion_tokens") or json.loads(corps)["max_tokens"]
        pire = (len(corps) / 2.5 * self.prix["entree"] + ecrits * self.prix["sortie"]) / 1e6
        with self.verrou:
            engage = self.depense + sum(self.reserves.values()) + pire
            if engage <= self.plafond:
                self.reserves[id(requete)] = pire
                return
        self._refuser(f"budget : {self.depense:.3f} $ dépensés, plafond {self.plafond:.3f} $")

    async def apres(self, reponse: httpx.Response) -> None:
        if self.prix is None:
            return
        await reponse.aread()
        try:
            lu = reponse.json()
        except ValueError:
            lu = {}
        usage = lu.get("usage") or {}
        cout = usage.get("cost")
        with self.verrou:
            pire = self.reserves.pop(id(reponse.request), 0.0)
            if cout is None:
                if reponse.is_error or "error" in lu:
                    return  # une erreur ne se facture pas
                cout = pire
                self.arret = "le fournisseur n'a pas renvoyé le coût : arrêt, pire coût compté"
            self.fournisseurs[lu.get("provider", "?")] += 1
            self._noter(lu.get("model"), cout, usage, lu.get("provider"))

    def _noter(self, modele, cout, usage, fournisseur) -> None:
        self.depense += cout
        ligne = {
            "modele": modele,
            "fournisseur": fournisseur,
            "cout": cout,
            "lus": usage.get("prompt_tokens"),
            "ecrits": usage.get("completion_tokens"),
            "reflexion": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        }
        with self.journal.open("a") as fichier:
            fichier.write(json.dumps(ligne) + "\n")
            fichier.flush()
            os.fsync(fichier.fileno())

    def fermer(self) -> None:
        """Une requête sans réponse a pu être facturée : son pire coût est compté."""
        for pire in self.reserves.values():
            self._noter("sans réponse", pire, {}, None)
        self.reserves.clear()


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

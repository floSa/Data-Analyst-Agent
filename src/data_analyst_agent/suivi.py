"""Le suivi des questions dans Langfuse, en option (``DAA_LANGFUSE_*``, vides = éteint).

Ce qui part : la question, la personne (identifiant et nom), la durée de chaque étape,
le modèle et ses jetons, le nom des sources consultées, le genre de l'erreur.

Ce qui ne part JAMAIS : la réponse, une ligne de données, une requête, du code, le texte
d'une erreur (une base y cite souvent la valeur fautive). Les fonctions ci-dessous
n'acceptent donc ni réponse ni message d'erreur.

La question, elle, part telle qu'écrite : une donnée tapée par la personne y reste.
Seuls les jetons et les clés y sont masqués, et elle est coupée à ``QUESTION_MAX``.

L'envoi se fait dans un fil à part, sans nouvel essai. Langfuse lent ou arrêté : la file
se remplit, puis les traces suivantes sont perdues. Une réponse n'attend jamais.
Format : https://langfuse.com/integrations/native/opentelemetry (OTLP en JSON).
"""

from __future__ import annotations

import json
import logging
import queue
import re
import threading
import time
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import httpx

from data_analyst_agent.config import Settings

logger = logging.getLogger("data_analyst_agent.suivi")

ASSISTANT = "assistant données"
QUESTION_MAX = 1000
_DELAI_S = 3.0
# Un jeton signé, une clé « sk-… », ce qui suit « Bearer », une longue suite hexadécimale.
_SECRETS = re.compile(
    r"eyJ[\w-]+\.[\w.-]+|\b[sp]k-[\w-]{8,}|\bbearer\s+\S{8,}|\b[0-9a-f]{32,}\b", re.IGNORECASE
)

_file: queue.Queue[tuple[Settings, list[dict[str, Any]]]] = queue.Queue(maxsize=100)
_fil: threading.Thread | None = None
_verrou = threading.Lock()
_perdues = 0


class Demande:
    """Ce qu'on retient d'une question, le temps d'y répondre."""

    def __init__(self, texte: str, login: str, nom: str) -> None:
        self.debut = time.time_ns()
        self.trace = uuid.uuid4().hex
        self.question = _SECRETS.sub("[masqué]", texte[: 5 * QUESTION_MAX])[:QUESTION_MAX]
        self.login = login
        self.nom = nom
        self.sources: list[str] = []  # les noms seulement
        self.erreur = ""  # un genre ou une référence d'incident, jamais un message
        self.etapes: list[dict[str, Any]] = []


_courante: ContextVar[Demande | None] = ContextVar("suivi", default=None)


def utilisateur() -> str:
    """L'identifiant à donner au serveur de modèles. Vide hors d'une question suivie."""
    d = _courante.get()
    return d.login if d else ""


def _genre(exc: BaseException) -> str:
    """Le genre de l'erreur et son code HTTP, jamais son texte."""
    reponse = getattr(exc, "response", None)
    code = getattr(exc, "status_code", None) or getattr(reponse, "status_code", None)
    return f"{type(exc).__name__} {code or ''}".strip()


@contextmanager
def demande(settings: Settings, texte: str, login: str, nom: str) -> Iterator[Demande]:
    """Entoure une question. Sans réglage, rien n'est retenu et rien ne part."""
    d = Demande(texte, login, nom)
    if not settings.langfuse_url:
        yield d
        return
    marque = _courante.set(d)
    try:
        yield d
    except Exception as exc:
        d.erreur = _genre(exc)
        raise
    finally:
        _courante.reset(marque)
        try:
            _deposer(settings, _etapes_otlp(d))
        except Exception as exc:  # une trace impossible à écrire ne casse pas la réponse
            _perdre(_genre(exc))


@contextmanager
def etape(nom: str, modele: str = "") -> Iterator[dict[str, int]]:
    """Chronomètre une étape. Un appel au modèle range ses jetons dans ce qui est rendu."""
    jetons: dict[str, int] = {}
    d = _courante.get()
    if d is None:
        yield jetons
        return
    debut, probleme = time.time_ns(), ""
    try:
        yield jetons
    except Exception as exc:
        probleme = _genre(exc)
        raise
    finally:
        d.etapes.append(
            {
                "nom": nom,
                "modele": modele,
                "jetons": jetons,
                "erreur": probleme,
                "debut": debut,
                "fin": time.time_ns(),
            }
        )


# ─── La mise en forme ─────────────────────────────────────────────────────────


def _etapes_otlp(d: Demande) -> list[dict[str, Any]]:
    fin = time.time_ns()
    racine = d.trace[:16]
    communs = {"langfuse.trace.name": ASSISTANT, "user.id": d.login}

    def otlp(
        ident: str, nom: str, debut: int, fin: int, probleme: str, attributs: Mapping[str, str]
    ) -> dict[str, Any]:
        rendu: dict[str, Any] = {
            "traceId": d.trace,
            "spanId": ident,
            "name": nom,
            "kind": 1,
            "startTimeUnixNano": str(debut),
            "endTimeUnixNano": str(fin),
            "attributes": [
                {"key": c, "value": {"stringValue": v}}
                for c, v in {**communs, **attributs}.items()
                if v
            ],
        }
        if ident != racine:
            rendu["parentSpanId"] = racine
        if probleme:
            rendu["status"] = {"code": 2, "message": probleme}
        return rendu

    attributs = {
        "langfuse.observation.input": d.question,
        "langfuse.observation.metadata.personne": d.nom,
        "langfuse.observation.metadata.sources": ", ".join(d.sources),
    }
    rendus = [otlp(racine, "question", d.debut, fin, d.erreur, attributs)]
    for e in d.etapes:
        propres = {}
        if e["modele"]:
            propres = {
                "langfuse.observation.type": "generation",
                "langfuse.observation.model.name": e["modele"],
                "langfuse.observation.usage_details": json.dumps(e["jetons"]),
            }
        rendus.append(
            otlp(uuid.uuid4().hex[:16], e["nom"], e["debut"], e["fin"], e["erreur"], propres)
        )
    return rendus


# ─── L'envoi ──────────────────────────────────────────────────────────────────


def _deposer(settings: Settings, etapes: list[dict[str, Any]]) -> None:
    """Range la trace dans la file et rend la main aussitôt."""
    global _fil
    try:
        _file.put_nowait((settings, etapes))
    except queue.Full:
        _perdre("file pleine")
        return
    with _verrou:
        if _fil is None or not _fil.is_alive():
            _fil = threading.Thread(target=_expedier, name="suivi", daemon=True)
            _fil.start()


def _expedier() -> None:
    with httpx.Client(timeout=_DELAI_S, trust_env=False) as client:
        while True:
            settings, etapes = _file.get()
            try:
                client.post(
                    f"{settings.langfuse_url.rstrip('/')}/api/public/otel/v1/traces",
                    auth=(settings.langfuse_public_key, settings.langfuse_secret_key),
                    headers={"x-langfuse-ingestion-version": "4"},
                    json={
                        "resourceSpans": [
                            {
                                "resource": {
                                    "attributes": [
                                        {"key": "service.name", "value": {"stringValue": ASSISTANT}}
                                    ]
                                },
                                "scopeSpans": [{"scope": {"name": "suivi"}, "spans": etapes}],
                            }
                        ]
                    },
                ).raise_for_status()
            except Exception as exc:  # le fil doit survivre à tout : c'est de l'observation
                _perdre(_genre(exc))


def _perdre(motif: str) -> None:
    """Au journal la première fois, puis toutes les cent."""
    global _perdues
    _perdues += 1
    if _perdues % 100 == 1:
        logger.warning("Suivi : trace perdue (%s), %d depuis le démarrage.", motif, _perdues)

"""Le suivi Langfuse : éteint sans réglage, muet sur les données, jamais dans le chemin."""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import ClassVar

import pytest
from pydantic import ValidationError
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.models.function import FunctionModel
from test_compte_commun import (  # noqa: F401 — les fixtures de la connexion commune
    CATALOGUE,
    ModeleComplaisant,
    _connecte,
    _demander,
    droits,
    keycloak,
    modele,
    settings,
)

from data_analyst_agent import suivi
from data_analyst_agent.agents.retrieval.catalog import load_catalog
from data_analyst_agent.api.app import create_app
from data_analyst_agent.config import Settings
from data_analyst_agent.llm import ModeleSuivi, build_model
from data_analyst_agent.orchestrator.graph import Orchestrator
from data_analyst_agent.orchestrator.plan import Plan

REGLAGES = {
    "langfuse_url": "http://langfuse.test",
    "langfuse_public_key": "pk-lf-essai",
    "langfuse_secret_key": "sk-lf-tres-secret",
}


class ModeleMouchard(ModeleComplaisant):
    """Le modèle complaisant, qui retient aussi au nom de qui on l'appelle, et peut tomber."""

    def __init__(self) -> None:
        super().__init__()
        self.utilisateurs: set[str | None] = set()
        self.panne: Exception | None = None

    def modele(self):
        return ModeleSuivi(FunctionModel(self._retenir, model_name="chat"))

    def _retenir(self, messages, info):
        self.utilisateurs.add((info.model_settings or {}).get("openai_user"))
        if self.panne:
            raise self.panne
        return self._repondre(messages, info)


@pytest.fixture
def mouchard() -> ModeleMouchard:
    return ModeleMouchard()


@pytest.fixture
def traces(monkeypatch) -> list:
    parties: list = []
    monkeypatch.setattr(suivi, "_deposer", lambda _reglages, etapes: parties.append(etapes))
    return parties


@pytest.fixture
def camille(tmp_path, settings, keycloak, mouchard, traces):  # noqa: F811
    for cle, valeur in REGLAGES.items():
        setattr(settings, cle, valeur)
    (tmp_path / "bulletins.csv").write_text("matricule_secret,montant\nA1,987654\n")
    (tmp_path / "pieces.csv").write_text("piece,quantite\nvis,12\n")
    (tmp_path / "oubli.csv").write_text("a\n1\n")
    (tmp_path / "catalogue.yaml").write_text(CATALOGUE, encoding="utf-8")
    app = create_app(
        orchestrator_factory=lambda: Orchestrator(
            settings=settings,
            model=mouchard.modele(),
            catalog=load_catalog(tmp_path / "catalogue.yaml"),
        ),
        settings=settings,
    )
    return _connecte(app, settings, keycloak, "camille")


def attributs(etape: dict) -> dict[str, str]:
    return {a["key"]: a["value"]["stringValue"] for a in etape["attributes"]}


def test_une_question_fait_une_trace_sans_donnees(camille, mouchard, traces) -> None:
    mouchard.plan = Plan(capability="query", source="paie", reason="Montants CONFIDENTIELS")
    question = "Montre les lignes de la source paie"
    assert "987654" in json.dumps(_demander(camille, question))
    [[racine, *etapes]] = traces
    assert attributs(racine) == {
        "langfuse.trace.name": "assistant données",
        "user.id": "id-camille",
        "langfuse.observation.input": question,
        "langfuse.observation.metadata.personne": "Camille",
        "langfuse.observation.metadata.sources": "paie",
    }
    assert "status" not in racine
    noms = {e["name"] for e in etapes}
    assert {"plan", "retrieval", "synthesize", "modèle"} <= noms
    assert all(e["parentSpanId"] == racine["spanId"] for e in etapes)
    assert all(attributs(e)["user.id"] == "id-camille" for e in etapes)
    appel = next(e for e in etapes if e["name"] == "modèle")
    assert attributs(appel)["langfuse.observation.model.name"] == "chat"
    assert json.loads(attributs(appel)["langfuse.observation.usage_details"])["input"] > 0
    # Une ligne, le nom d'une colonne, la requête, la description du catalogue.
    tout = json.dumps(traces, ensure_ascii=False)
    assert not any(m in tout for m in ("987654", "matricule", "SELECT", "CONFIDENTIELS"))
    # Le serveur de modèles, lui, reçoit l'identifiant et jamais le nom.
    assert mouchard.utilisateurs == {"id-camille"}


def test_une_source_inventee_n_est_pas_une_source_consultee(camille, mouchard, traces) -> None:
    mouchard.plan = Plan(capability="query", source="oubliee")
    _demander(camille, "Montre les lignes")
    assert "langfuse.observation.metadata.sources" not in attributs(traces[0][0])


def test_une_panne_se_voit_par_son_genre_jamais_par_son_texte(camille, mouchard, traces) -> None:
    mouchard.panne = ModelHTTPError(500, "chat", body="salaire de 987654")
    erreur = _demander(camille, "Montre les lignes de la source paie")["error"]
    racine, *etapes = traces[0]
    assert racine["status"]["code"] == 2
    assert racine["status"]["message"].startswith("incident ")
    assert racine["status"]["message"] in erreur
    assert {e["status"]["message"] for e in etapes if "status" in e} == {"ModelHTTPError 500"}
    assert "987654" not in json.dumps(traces)


def test_sans_reglage_rien_ne_part_et_rien_ne_change(
    camille,
    settings,  # noqa: F811
    mouchard,
    traces,
) -> None:
    settings.langfuse_url = ""
    _demander(camille, "Montre les lignes de la source paie")
    assert traces == []
    assert mouchard.utilisateurs == {None}
    assert not isinstance(build_model(settings), ModeleSuivi)
    assert isinstance(build_model(Settings(_env_file=None, **REGLAGES)), ModeleSuivi)


@pytest.mark.parametrize("oubli", REGLAGES)
def test_un_suivi_a_moitie_regle_ne_demarre_pas(oubli) -> None:
    with pytest.raises(ValidationError, match="suivi incomplet"):
        Settings(_env_file=None, **(REGLAGES | {oubli: ""}))


@pytest.mark.parametrize(
    "secret",
    ["eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl", "sk-lf-0123456789", "Bearer abcdefghij", "0a" * 16],
)
def test_un_secret_tape_dans_la_question_est_masque(secret) -> None:
    question = suivi.Demande(f"Que vaut {secret} ? " + "x" * 5000, "l", "n").question
    assert question.startswith("Que vaut [masqué] ?")
    assert secret not in question
    assert len(question) == suivi.QUESTION_MAX


# -- l'envoi ----------------------------------------------------------------------


class _Langfuse(BaseHTTPRequestHandler):
    recus: ClassVar[list] = []
    codes: ClassVar[list] = []

    def do_POST(self) -> None:
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.recus.append((self.path, corps))
        self.send_response(self.codes.pop(0) if self.codes else 200)
        self.end_headers()

    def log_message(self, *_) -> None:
        pass


def test_l_envoi_survit_a_une_erreur_de_langfuse(monkeypatch, caplog) -> None:
    serveur = HTTPServer(("127.0.0.1", 0), _Langfuse)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    adresse = {"langfuse_url": f"http://127.0.0.1:{serveur.server_port}/"}
    reglages = Settings(_env_file=None, **(REGLAGES | adresse))
    monkeypatch.setattr(suivi, "_perdues", 0)
    _Langfuse.recus, _Langfuse.codes = [], [500]
    with caplog.at_level(logging.WARNING):
        for n in range(2):
            suivi._deposer(reglages, [{"n": n}])
        limite = time.monotonic() + 5
        while len(_Langfuse.recus) < 2 and time.monotonic() < limite:
            time.sleep(0.01)
    serveur.shutdown()
    assert [c["resourceSpans"][0]["scopeSpans"][0]["spans"] for _, c in _Langfuse.recus] == [
        [{"n": 0}],
        [{"n": 1}],
    ]
    assert _Langfuse.recus[0][0] == "/api/public/otel/v1/traces"
    assert "HTTPStatusError 500" in caplog.text
    assert "tres-secret" not in caplog.text


def test_langfuse_muet_ne_fait_attendre_personne(monkeypatch) -> None:
    """La file est bornée : au-delà, les traces se perdent, sans bloquer."""
    monkeypatch.setattr(suivi, "_file", queue.Queue(maxsize=2))
    monkeypatch.setattr(suivi, "_fil", threading.current_thread())  # un fil occupé ailleurs
    monkeypatch.setattr(suivi, "_perdues", 0)
    debut = time.monotonic()
    for _ in range(50):
        suivi._deposer(Settings(_env_file=None), [])
    assert time.monotonic() - debut < 0.5
    assert suivi._perdues == 48


def test_une_trace_impossible_a_ecrire_ne_casse_pas_la_reponse(
    camille, mouchard, traces, monkeypatch
) -> None:
    def echouer(_demande):
        raise TypeError("trace mal formée")

    monkeypatch.setattr(suivi, "_etapes_otlp", echouer)
    mouchard.plan = Plan(capability="query", source="paie")
    assert "987654" in json.dumps(_demander(camille, "montre toutes les lignes de paie"))
    assert traces == []

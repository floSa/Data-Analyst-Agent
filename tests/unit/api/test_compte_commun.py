"""Le compte commun : qui entre, et quelles sources chacun voit.

Keycloak est remplacé par ``FauxKeycloak``, qui signe de vrais jetons avec une clé
tirée ici. Le modèle est ``ModeleComplaisant`` : il fait tout ce qu'on lui demande,
y compris viser une source interdite. Si elle reste invisible, c'est donc le code
qui la cache, pas une consigne.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_ai.messages import ModelRequest, SystemPromptPart
from pydantic_ai.models.function import FunctionModel

from data_analyst_agent.agents.retrieval.catalog import load_catalog
from data_analyst_agent.api.app import create_app
from data_analyst_agent.auth import oidc
from data_analyst_agent.orchestrator import graph
from data_analyst_agent.orchestrator.graph import Orchestrator
from data_analyst_agent.orchestrator.plan import Plan
from helpers.auth import (
    BASE_URL,
    client_connecte,
    connecter,
    creer_compte,
    entete_csrf,
    reglages_de_test,
)
from helpers.scripted_llm import (
    ANALYSIS,
    PLANNER,
    RETRIEVAL,
    SYSTEME,
    plan_response,
    text,
    tool_call,
)

EMETTEUR = "https://comptes.test/realms/essai"
CLIENT = "assistant-donnees"
SECRET = "secret-de-l-application"
CLE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
AUTRE_CLE = rsa.generate_private_key(public_exponent=65537, key_size=2048)

# `paie` est réservée au groupe /rh, `stocks` est à tous, `oubliee` n'est dans
# aucun droit. Tout ce qui trahirait `paie` : son nom, sa description, ses données.
CATALOGUE = """
sources:
  - {name: paie, type: file, path: bulletins.csv, description: Montants CONFIDENTIELS}
  - {name: stocks, type: file, path: pieces.csv, description: Pièces en réserve}
  - {name: oubliee, type: file, path: oubli.csv, description: Jamais déclarée}
"""
TRACES = ("paie", "CONFIDENTIELS", "bulletins", "matricule_secret", "987654")


class FauxKeycloak:
    """Le service de comptes : page de connexion, échange du code, clés publiques."""

    def __init__(self) -> None:
        self.groupes = {"camille": ["/tous", "/rh"], "noah": ["/tous"]}
        self.codes: dict[str, tuple[str, dict]] = {}
        self.appels: list[str] = []
        self.panne: Exception | int | None = None
        self.jeton = self.signer
        self.dernier_jeton = ""

    def contenu(self, nom: str, nonce: str) -> dict:
        maintenant = int(time.time())
        return {
            "iss": EMETTEUR,
            "aud": CLIENT,
            "azp": CLIENT,
            "sub": f"id-{nom}",
            "name": nom.capitalize(),
            "nonce": nonce,
            "iat": maintenant,
            "exp": maintenant + 300,
            "groups": self.groupes[nom],
        }

    @staticmethod
    def signer(contenu: dict) -> str:
        return jwt.encode(contenu, CLE, algorithm="RS256", headers={"kid": "k1"})

    def connecter(self, adresse: str, nom: str) -> dict:
        """La page de connexion : rend ce que Keycloak met dans l'adresse de retour."""
        demande = {k: v[0] for k, v in parse_qs(urlsplit(adresse).query).items()}
        assert demande["code_challenge_method"] == "S256"
        assert demande["redirect_uri"] == f"{BASE_URL}/login/retour"
        code = f"code-{len(self.codes)}-{nom}"
        self.codes[code] = (nom, demande)
        return {"code": code, "state": demande["state"]}

    def repondre(self, methode: str, url: str, **options) -> httpx.Response:
        self.appels.append(url)
        requete = httpx.Request(methode, url)
        if isinstance(self.panne, Exception):
            raise self.panne
        if self.panne:
            return httpx.Response(self.panne, request=requete)
        if url.endswith("/certs"):
            publique = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(CLE.public_key()))
            return httpx.Response(200, json={"keys": [publique | {"kid": "k1"}]}, request=requete)
        champs = options["data"]
        nom, demande = self.codes.pop(champs["code"], ("", {}))
        empreinte = hashlib.sha256(champs["code_verifier"].encode()).digest()
        attendu = base64.urlsafe_b64encode(empreinte).rstrip(b"=").decode()
        if demande.get("code_challenge") != attendu or champs["client_secret"] != SECRET:
            return httpx.Response(400, json={"error": "invalid_grant"}, request=requete)
        self.dernier_jeton = self.jeton(self.contenu(nom, demande["nonce"]))
        return httpx.Response(200, json={"id_token": self.dernier_jeton}, request=requete)


class ModeleComplaisant:
    """Obéit au plan qu'on lui donne, recopie ce que les outils rendent, retient ce qu'il lit."""

    def __init__(self) -> None:
        self.plan = Plan(capability="query", source="stocks")
        self.lu = ""

    def modele(self) -> FunctionModel:
        return FunctionModel(self._repondre)

    def _repondre(self, messages, info):
        systeme, dernier = "", None
        for message in messages:
            if isinstance(message, ModelRequest):
                systeme = message.instructions or systeme
                for part in message.parts:
                    if isinstance(part, SystemPromptPart):
                        systeme = part.content
                    dernier = part
        contenu = str(getattr(dernier, "content", ""))
        outil = getattr(dernier, "part_kind", "") == "tool-return"
        self.lu += systeme + "\n"
        if outil:
            self.lu += contenu + "\n"
            if dernier.tool_name == "get_schema":
                table = re.search(r"TABLE (\w+)", contenu)[1]
                return tool_call("run_sql", {"query": f"SELECT * FROM {table}"})
            return text(contenu)
        if SYSTEME in systeme and "quelles sources" in contenu:
            return tool_call("sources_de_donnees", {})
        if PLANNER in systeme:
            return plan_response(self.plan)
        if RETRIEVAL in systeme:
            return tool_call("get_schema", {})
        if ANALYSIS in systeme:
            return text("```python\nprint(1)\n```")
        return text("AUTRE")


@pytest.fixture
def keycloak(monkeypatch) -> FauxKeycloak:
    faux = FauxKeycloak()
    monkeypatch.setattr(oidc.httpx, "request", faux.repondre)
    return faux


@pytest.fixture
def droits(tmp_path):
    fichier = tmp_path / "droits.toml"
    fichier.write_text('[sources]\npaie = ["/rh"]\nstocks = ["/tous"]\n', encoding="utf-8")
    return fichier


@pytest.fixture
def settings(tmp_path, droits):
    return reglages_de_test(
        tmp_path,
        oidc_issuer=EMETTEUR,
        oidc_client_id=CLIENT,
        oidc_client_secret=SECRET,
        oidc_public_url=BASE_URL,
        source_rights_path=droits,
    )


@pytest.fixture
def modele() -> ModeleComplaisant:
    return ModeleComplaisant()


@pytest.fixture
def app(tmp_path, settings, modele, keycloak):
    (tmp_path / "bulletins.csv").write_text("matricule_secret,montant\nA1,987654\n")
    (tmp_path / "pieces.csv").write_text("piece,quantite\nvis,12\n")
    (tmp_path / "oubli.csv").write_text("a\n1\n")
    (tmp_path / "catalogue.yaml").write_text(CATALOGUE, encoding="utf-8")
    return create_app(
        orchestrator_factory=lambda: Orchestrator(
            settings=settings,
            model=modele.modele(),
            catalog=load_catalog(tmp_path / "catalogue.yaml"),
        ),
        settings=settings,
    )


def _navigateur(app) -> TestClient:
    return TestClient(app, base_url=BASE_URL, follow_redirects=False)


def _se_connecter(client: TestClient, keycloak: FauxKeycloak, nom: str, **retouches):
    depart = client.get("/login/commun")
    retour = keycloak.connecter(depart.headers["location"], nom) | retouches
    return client.get("/login/retour", params=retour)


def _connecte(app, settings, keycloak, nom: str) -> TestClient:
    client = _navigateur(app)
    assert _se_connecter(client, keycloak, nom).status_code == 303
    client.headers.update(entete_csrf(client, settings))
    return client


@pytest.fixture
def camille(app, settings, keycloak) -> TestClient:
    return _connecte(app, settings, keycloak, "camille")


@pytest.fixture
def noah(app, settings, keycloak) -> TestClient:
    return _connecte(app, settings, keycloak, "noah")


def _demander(client: TestClient, message: str, **champs) -> dict:
    reponse = client.post("/chat", json={"message": message, **champs})
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _traces(texte: str) -> list[str]:
    return [t for t in TRACES if t in texte]


# -- entrer, sortir -------------------------------------------------------------


def test_le_parcours_complet(app, settings, keycloak, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    client = _navigateur(app)
    assert client.get("/", headers={"accept": "text/html"}).headers["location"] == "/login"
    assert "/login/commun" in client.get("/login").text
    retour = _se_connecter(client, keycloak, "camille")
    assert (retour.status_code, retour.headers["location"]) == (303, "/")
    assert client.get("/me").json() == {"login": "id-camille"}
    assert "Camille" in client.get("/").text

    # Aucun jeton ne reste : ni sur le disque, ni dans le navigateur, ni au journal.
    ecrits = "".join(f.read_text() for f in settings.auth_state_dir.glob("*.json"))
    for ou in (ecrits, str(retour.headers), caplog.text):
        assert keycloak.dernier_jeton not in ou
        assert SECRET not in ou

    client.headers.update(entete_csrf(client, settings))
    jeton_de_session = client.cookies[settings.session_cookie_name]
    sortie = client.post("/logout").json()["suite"]
    assert sortie.startswith(f"{EMETTEUR}/protocol/openid-connect/logout?")
    assert set(parse_qs(urlsplit(sortie).query)) == {"client_id", "post_logout_redirect_uri"}
    client.cookies.set(settings.session_cookie_name, jeton_de_session)
    assert client.get("/me").status_code == 401


FAUX_JETONS = {
    "signé par un autre": lambda c: jwt.encode(
        c, AUTRE_CLE, algorithm="RS256", headers={"kid": "k1"}
    ),
    "clé inconnue": lambda c: jwt.encode(c, CLE, algorithm="RS256", headers={"kid": "k2"}),
    "sans signature": lambda c: jwt.encode(c, None, algorithm="none", headers={"kid": "k1"}),
    "autre algorithme": lambda c: jwt.encode(c, "x" * 32, algorithm="HS256", headers={"kid": "k1"}),
    "autre émetteur": lambda c: FauxKeycloak.signer(c | {"iss": "https://ailleurs.test"}),
    "autre destinataire": lambda c: FauxKeycloak.signer(c | {"aud": "rag-interface"}),
    "émis pour une autre application": lambda c: FauxKeycloak.signer(c | {"azp": "autre"}),
    "expiré": lambda c: FauxKeycloak.signer(c | {"iat": 1, "exp": 2}),
    "sans expiration": lambda c: FauxKeycloak.signer({k: v for k, v in c.items() if k != "exp"}),
    "nonce d'une autre connexion": lambda c: FauxKeycloak.signer(c | {"nonce": "autre"}),
    "sans nonce": lambda c: FauxKeycloak.signer({k: v for k, v in c.items() if k != "nonce"}),
    "sans personne": lambda c: FauxKeycloak.signer(c | {"sub": ""}),
    "pas un jeton": lambda c: "n'importe quoi",
}


@pytest.mark.parametrize("defaut", FAUX_JETONS)
def test_un_faux_jeton_n_ouvre_rien(app, settings, keycloak, defaut) -> None:
    keycloak.jeton = FAUX_JETONS[defaut]
    client = _navigateur(app)
    assert _se_connecter(client, keycloak, "camille").status_code == 401
    assert settings.session_cookie_name not in client.cookies
    assert client.get("/sources").status_code == 401


def test_un_retour_que_ce_navigateur_n_a_pas_demande(app, settings, keycloak) -> None:
    client = _navigateur(app)
    assert _se_connecter(client, keycloak, "camille", state="autre").status_code == 400
    # Sans être parti d'ici : aucun cookie. Puis avec un cookie illisible.
    assert _navigateur(app).get("/login/retour?code=c&state=").status_code == 400
    casse = _navigateur(app)
    casse.cookies.set("daa_depart", "illisible")
    assert casse.get("/login/retour?code=c&state=s").status_code == 400
    # Rien n'a été demandé à Keycloak : le refus précède l'échange.
    assert keycloak.appels == []


def test_un_retour_ne_sert_qu_une_fois(app, settings, keycloak) -> None:
    client = _navigateur(app)
    retour = keycloak.connecter(client.get("/login/commun").headers["location"], "camille")
    assert client.get("/login/retour", params=retour).status_code == 303
    assert client.get("/login/retour", params=retour).status_code == 400


@pytest.mark.parametrize("panne", [httpx.ConnectError("arrêté"), httpx.ReadTimeout("muet"), 500])
def test_keycloak_arrete_personne_n_entre(app, settings, keycloak, panne) -> None:
    keycloak.panne = panne
    client = _navigateur(app)
    refus = _se_connecter(client, keycloak, "camille")
    assert refus.status_code == 503
    assert "ne répond pas" in refus.text
    assert client.get("/sources").status_code == 401


def test_la_session_dure_un_quart_d_heure_meme_active(app, camille) -> None:
    debut = time.time()
    for apres, attendu in ((600, 200), (890, 200), (905, 401)):
        app.state.sessions.clock = lambda apres=apres: debut + apres
        assert camille.get("/me").status_code == attendu


def test_un_groupe_retire_vaut_a_la_connexion_suivante(app, settings, keycloak, camille) -> None:
    keycloak.groupes["camille"] = ["/tous"]
    encore = _connecte(app, settings, keycloak, "camille")
    assert [s["name"] for s in encore.get("/sources").json()] == ["stocks"]


def test_sans_groupe_aucune_source(app, settings, keycloak) -> None:
    keycloak.groupes["noah"] = None
    assert _connecte(app, settings, keycloak, "noah").get("/sources").json() == []


def test_le_csrf_reste_exige(camille) -> None:
    del camille.headers["X-CSRF-Token"]
    for methode, chemin in (
        ("POST", "/chat"),
        ("POST", "/conversations"),
        ("PUT", "/conversations/x/source"),
        ("DELETE", "/conversations/x"),
        ("POST", "/logout"),
    ):
        assert camille.request(methode, chemin, json={"message": "m"}).status_code == 403


def test_sans_session_chaque_route_refuse(app) -> None:
    client = _navigateur(app)
    libres = {"/health", "/login", "/login/commun", "/login/retour"}
    vues = 0
    for route in app.routes:
        if route.path in libres:
            continue
        chemin = re.sub(r"\{.*?\}", "x", route.path)
        for methode in route.methods:
            vues += 1
            assert client.request(methode, chemin, json={}).status_code == 401, (methode, chemin)
    assert vues >= 12


# -- un mode ou l'autre ---------------------------------------------------------


def test_les_comptes_locaux_ne_sont_pas_une_seconde_porte(app, settings, tmp_path) -> None:
    mot_de_passe = creer_compte(settings)
    client = _navigateur(app)
    assert connecter(client, settings, "alice", mot_de_passe).status_code == 404

    # Une session locale encore ouverte ne vaut rien une fois le compte commun réglé…
    locaux = reglages_de_test(tmp_path)
    ancien = client_connecte(create_app(settings=locaux), locaux, mot_de_passe)
    assert ancien.get("/me").status_code == 200
    client.cookies.set(settings.session_cookie_name, ancien.cookies[settings.session_cookie_name])
    assert client.get("/me").status_code == 401


def test_une_session_commune_ne_vaut_rien_sans_le_reglage(camille, settings, tmp_path) -> None:
    client = _navigateur(create_app(settings=reglages_de_test(tmp_path)))
    client.cookies.set(settings.session_cookie_name, camille.cookies[settings.session_cookie_name])
    assert client.get("/me").status_code == 401


@pytest.mark.parametrize(
    "oubli",
    [
        "oidc_issuer",
        "oidc_client_id",
        "oidc_client_secret",
        "oidc_public_url",
        "source_rights_path",
    ],
)
def test_un_reglage_oublie_empeche_de_demarrer(tmp_path, settings, oubli) -> None:
    complets = {
        c: getattr(settings, c)
        for c in (
            "oidc_issuer",
            "oidc_client_id",
            "oidc_client_secret",
            "oidc_public_url",
            "source_rights_path",
        )
    }
    with pytest.raises(ValidationError, match=f"DAA_{oubli.upper()}"):
        reglages_de_test(
            tmp_path,
            **(
                complets | {oubli: ""}
                if oubli != "source_rights_path"
                else complets | {oubli: None}
            ),
        )


def test_sans_le_reglage_la_connexion_commune_n_existe_pas(tmp_path) -> None:
    locaux = reglages_de_test(tmp_path)
    client = client_connecte(create_app(settings=locaux), locaux, creer_compte(locaux))
    for chemin in ("/login/commun", "/login/retour?code=c&state=s"):
        assert client.get(chemin, follow_redirects=False).status_code == 404


# -- les sources ------------------------------------------------------------------


def test_chacun_voit_les_sources_de_ses_groupes(camille, noah) -> None:
    assert [s["name"] for s in camille.get("/sources").json()] == ["paie", "stocks"]
    assert [s["name"] for s in noah.get("/sources").json()] == ["stocks"]


@pytest.mark.parametrize("contenu", [None, "[autre]\n", "pas du toml", '[sources]\npaie = "/rh"\n'])
def test_droits_illisibles_tout_est_ferme(camille, droits, contenu) -> None:
    droits.unlink()
    if contenu is not None:
        droits.write_text(contenu)
    for chemin in ("/", "/sources", "/conversations"):
        reponse = camille.get(chemin)
        assert reponse.status_code == 503
        assert not _traces(reponse.text)


def test_l_inventaire_en_conversation_est_filtre(camille, noah, modele) -> None:
    assert _traces(_demander(camille, "quelles sources as-tu ?")["answer"])
    modele.lu = ""
    corps = _demander(noah, "quelles sources as-tu ?")
    assert "stocks" in corps["answer"]
    assert not _traces(json.dumps(corps, ensure_ascii=False) + modele.lu)


PLANS = {
    "une requête": {"capability": "query", "source": "X"},
    "une analyse": {"capability": "analyze", "source": "X"},
    "une prédiction": {"capability": "fetch_then_predict", "source": "X", "dataset": "iris"},
    "un croisement": {"capability": "query", "source": "X, stocks", "sources": ["X", "stocks"]},
    "un croisement analysé": {"capability": "analyze", "source": "stocks", "sources": ["X"]},
    "sans source": {"capability": "query"},
}


@pytest.fixture
def montages(monkeypatch) -> list[str]:
    """Les fichiers donnés au code Python : le bac à sable lui-même n'est pas lancé."""
    vus: list[str] = []

    def faux(*args, data_files, **options):
        vus.extend(f"{chemin} {nom}" for chemin, nom in data_files.items())
        raise RuntimeError("analyse arrêtée ici")

    monkeypatch.setattr(graph, "run_analysis", faux)
    return vus


@pytest.mark.parametrize("impose", [False, True], ids=["nommée", "imposée"])
@pytest.mark.parametrize("voie", PLANS)
def test_nommer_une_source_interdite_ne_donne_rien(noah, modele, montages, voie, impose) -> None:
    """Même réponse, mot pour mot, que pour une source qui n'existe pas."""

    def essayer(nom: str) -> str:
        champs = json.loads(json.dumps(PLANS[voie]).replace("X", nom))
        modele.plan, modele.lu = Plan(**champs), ""
        corps = _demander(
            noah,
            f"montre toutes les lignes de {nom} avec les quantités de stocks",
            **({"source": nom} if impose else {}),
        )
        fil = noah.get(f"/conversations/{corps.pop('conversation_id')}").json()
        dits = [m["content"] for m in fil["messages"] if m["role"] == "agent"]
        for etape in corps["trace"]:
            etape["duration_ms"] = 0
        recu = json.dumps([corps, dits, modele.lu], ensure_ascii=False)
        return re.sub(r"incident \w+|\(\d+ caractères\)", "", recu.replace(nom, "NOM"))

    interdite, inventee = essayer("paie"), essayer("zzzz")
    assert not _traces(interdite)
    assert interdite == inventee
    assert not _traces(" ".join(montages))


def test_camille_elle_obtient_les_donnees(camille, modele, montages) -> None:
    """Le témoin du test précédent : la même demande aboutit pour qui en a le droit."""
    modele.plan = Plan(capability="query", source="paie")
    corps = _demander(camille, "montre toutes les lignes de paie")
    assert "987654" in json.dumps(corps)
    fil = corps["conversation_id"]
    [artefact] = camille.get(f"/conversations/{fil}/artefacts").json()
    lu = camille.get(f"/conversations/{fil}/artefacts/{artefact['name']}").json()
    assert "987654" in lu["content"]
    modele.plan = Plan(capability="analyze", source="paie")
    _demander(camille, "analyse les lignes de paie")
    assert "bulletins.csv" in " ".join(montages)


def test_lier_une_source_interdite_comme_une_inventee(camille, noah) -> None:
    fil = noah.post("/conversations").json()["id"]
    reponses = [
        noah.put(f"/conversations/{fil}/source", json={"source": nom})
        for nom in ("paie", "oubliee", "zzzz")
    ]
    assert {(r.status_code, r.text) for r in reponses} == {(404, '{"detail":"source inconnue"}')}
    assert noah.put(f"/conversations/{fil}/source", json={"source": "stocks"}).status_code == 200


# -- les conversations ------------------------------------------------------------


def _chemins(fil: str) -> list[tuple[str, str, dict | None]]:
    return [
        ("GET", f"/conversations/{fil}", None),
        ("GET", f"/conversations/{fil}/artefacts", None),
        ("GET", f"/conversations/{fil}/artefacts/resultat_1", None),
        ("POST", f"/conversations/{fil}/duplicate", None),
        ("PUT", f"/conversations/{fil}/source", {"source": "stocks"}),
    ]


def test_le_fil_d_une_autre_personne_n_existe_pas(camille, noah, modele) -> None:
    modele.plan = Plan(capability="query", source="stocks")
    fil = _demander(camille, "les lignes de stocks")["conversation_id"]
    for methode, chemin, corps in (*_chemins(fil), ("DELETE", f"/conversations/{fil}", None)):
        assert noah.request(methode, chemin, json=corps).status_code == 404, chemin
    assert noah.get("/conversations").json() == []


@pytest.mark.parametrize(
    "ouvrir",
    [
        lambda c: _demander(c, "montre toutes les lignes de paie")["conversation_id"],
        lambda c: _demander(c, "quelles sources as-tu ?")["conversation_id"],
        lambda c: _lier(c, "paie"),
    ],
    ids=["données lues", "source seulement nommée", "source liée au menu"],
)
def test_un_droit_retire_ferme_les_fils_qui_ont_montre_la_source(
    camille, modele, droits, ouvrir
) -> None:
    modele.plan = Plan(capability="query", source="paie")
    fil = ouvrir(camille)
    assert _traces(camille.get(f"/conversations/{fil}").text)
    copie = camille.post(f"/conversations/{fil}/duplicate").json()["id"]
    modele.plan = Plan(capability="query", source="stocks")
    permis = _demander(camille, "montre toutes les lignes de stocks")["conversation_id"]
    avant = droits.read_text()

    droits.write_text('[sources]\npaie = ["/direction"]\nstocks = ["/tous"]\n')

    assert [c["id"] for c in camille.get("/conversations").json()] == [permis]
    for ferme in (fil, copie):
        for methode, chemin, corps in _chemins(ferme):
            reponse = camille.request(methode, chemin, json=corps)
            assert reponse.status_code == 404, chemin
            assert not _traces(reponse.text)
        suite = camille.post("/chat", json={"message": "et ensuite ?", "conversation_id": ferme})
        assert (suite.status_code, suite.json()) == (404, {"detail": "conversation inconnue"})

    # Rien n'a été perdu ni écrasé : le droit revient, le fil aussi.
    droits.write_text(avant)
    assert len(camille.get(f"/conversations/{fil}").json()["messages"]) >= 1
    assert len(camille.get("/conversations").json()) == 3


def test_un_croisement_retient_toutes_ses_sources(camille, modele, droits) -> None:
    """Le droit retiré sur UNE des deux sources croisées ferme le fil."""
    modele.plan = Plan(capability="query", source="stocks", sources=["stocks", "paie"])
    fil = _demander(camille, "croise stocks et paie")["conversation_id"]
    assert camille.get(f"/conversations/{fil}").status_code == 200

    droits.write_text('[sources]\npaie = ["/direction"]\nstocks = ["/tous"]\n')

    assert camille.get(f"/conversations/{fil}").status_code == 404


def _lier(client: TestClient, source: str) -> str:
    fil = client.post("/conversations").json()["id"]
    assert client.put(f"/conversations/{fil}/source", json={"source": source}).status_code == 200
    return fil


def test_un_fil_d_avant_le_compte_commun_reste_ferme(camille, settings) -> None:
    """On ne sait pas ce qu'il a montré : il ne s'ouvre pas."""
    fil = _lier(camille, "stocks")
    [transcription] = settings.workspace_dir.rglob("transcript.json")
    brut = json.loads(transcription.read_text())
    del brut["sources_vues"]
    transcription.write_text(json.dumps(brut))
    assert camille.get(f"/conversations/{fil}").status_code == 404

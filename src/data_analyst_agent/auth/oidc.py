"""Connexion par un compte commun (OpenID Connect), en option.

Parcours par code avec PKCE, auprès de Keycloak. L'application échange le code
de serveur à serveur, vérifie le jeton d'identité, n'en garde que l'identifiant,
le nom et les groupes, puis ouvre SA session : aucun jeton n'est conservé, ni sur
le disque, ni dans le navigateur.

Rien n'est mis en cache : une connexion par quart d'heure et par personne ne
justifie pas de garder les clés. Service de comptes arrêté : pas de connexion.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
from urllib.parse import urlencode

import httpx
import jwt
from pydantic import BaseModel

from data_analyst_agent.config import Settings

logger = logging.getLogger("data_analyst_agent.auth.oidc")

RETOUR = "/login/retour"
DELAI = 5.0


class ConnexionRefuseeError(Exception):
    """La connexion n'aboutit pas. ``code`` est le statut HTTP à rendre."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


class Depart(BaseModel):
    """Ce que le navigateur garde entre le départ vers Keycloak et le retour."""

    state: str
    nonce: str
    verificateur: str


class Identite(BaseModel):
    """La personne, telle que son jeton VÉRIFIÉ la décrit."""

    sub: str  # stable, là où un nom ou une adresse changent de main
    nom: str
    groupes: list[str]


def _adresse(reglages: Settings, service: str, *, interne: bool) -> str:
    base = (interne and reglages.oidc_internal_url) or reglages.oidc_issuer
    return f"{base}/protocol/openid-connect/{service}"


def preparer(reglages: Settings) -> tuple[str, Depart]:
    """L'adresse de connexion chez Keycloak, et ce qu'il faudra retrouver au retour."""
    depart = Depart(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        verificateur=secrets.token_urlsafe(48),
    )
    empreinte = hashlib.sha256(depart.verificateur.encode()).digest()
    champs = {
        "client_id": reglages.oidc_client_id,
        "redirect_uri": reglages.oidc_public_url + RETOUR,
        "response_type": "code",
        "scope": "openid profile",
        "state": depart.state,
        "nonce": depart.nonce,
        "code_challenge": base64.urlsafe_b64encode(empreinte).rstrip(b"=").decode(),
        "code_challenge_method": "S256",
    }
    return f"{_adresse(reglages, 'auth', interne=False)}?{urlencode(champs)}", depart


def adresse_de_sortie(reglages: Settings) -> str:
    """Où finir la déconnexion : sans elle, le bouton de connexion rouvrirait sans mot de passe.

    Sans ``id_token_hint`` : ce serait un jeton dans une adresse. Keycloak demande
    donc une confirmation.
    """
    champs = {
        "client_id": reglages.oidc_client_id,
        "post_logout_redirect_uri": reglages.oidc_public_url + "/login",
    }
    return f"{_adresse(reglages, 'logout', interne=False)}?{urlencode(champs)}"


def _appeler(methode: str, url: str, **options) -> dict:
    try:
        reponse = httpx.request(methode, url, timeout=DELAI, **options)
        reponse.raise_for_status()
        corps = reponse.json()
    except httpx.HTTPStatusError as exc:
        # Le statut seul : le corps de la réponse n'a rien à faire dans un journal.
        logger.warning("service de comptes : %s a répondu %d", url, exc.response.status_code)
        if exc.response.status_code < 500:
            raise ConnexionRefuseeError(401, "Connexion refusée. Recommencez.") from exc
        raise ConnexionRefuseeError(503, "Le service de connexion ne répond pas.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("service de comptes injoignable (%s) : %s", url, type(exc).__name__)
        raise ConnexionRefuseeError(503, "Le service de connexion ne répond pas.") from exc
    return corps if isinstance(corps, dict) else {}


def terminer(reglages: Settings, code: str, depart: Depart) -> Identite:
    """Échange le code et rend la personne prouvée. Lève ``ConnexionRefuseeError`` sinon."""
    reponse = _appeler(
        "POST",
        _adresse(reglages, "token", interne=True),
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": reglages.oidc_public_url + RETOUR,
            "client_id": reglages.oidc_client_id,
            "client_secret": reglages.oidc_client_secret,
            "code_verifier": depart.verificateur,
        },
    )
    cles = _appeler("GET", _adresse(reglages, "certs", interne=True))
    try:
        jeton = str(reponse.get("id_token", ""))
        kid = jwt.get_unverified_header(jeton).get("kid")
        cle = next((c for c in jwt.PyJWKSet.from_dict(cles).keys if c.key_id == kid), None)
        if cle is None:
            raise jwt.InvalidKeyError("clé de signature inconnue")
        contenu = jwt.decode(
            jeton,
            cle,
            # Écrit ici, jamais lu dans le jeton : il choisirait sa propre serrure.
            algorithms=["RS256"],
            issuer=reglages.oidc_issuer,
            audience=reglages.oidc_client_id,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]},
        )
        if not contenu["sub"]:
            raise jwt.InvalidTokenError("sub vide")
        if contenu.get("azp", reglages.oidc_client_id) != reglages.oidc_client_id:
            raise jwt.InvalidTokenError("jeton émis pour une autre application")
        if not secrets.compare_digest(str(contenu["nonce"]).encode(), depart.nonce.encode()):
            raise jwt.InvalidTokenError("nonce inattendu")
    except jwt.PyJWTError as exc:
        # Le motif reste au journal : il aiderait surtout à ajuster un faux jeton.
        logger.warning("jeton d'identité refusé : %s", exc)
        raise ConnexionRefuseeError(401, "Connexion refusée. Recommencez.") from exc
    groupes = contenu.get("groups")
    return Identite(
        sub=contenu["sub"],
        nom=str(contenu.get("name") or contenu.get("preferred_username") or contenu["sub"]),
        groupes=[g for g in groupes if isinstance(g, str)] if isinstance(groupes, list) else [],
    )

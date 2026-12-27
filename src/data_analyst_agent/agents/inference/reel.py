"""La donnée réelle à côté de la prédiction, quand la question demande les deux.

« Le modèle prédit-il bien ce qui lui est arrivé ? » ne recevait que la prédiction : la requête ne
lisait que les colonnes du modèle, et la réponse ne montrait que sa sortie. La colonne réelle est
celle que le registre déclare (``target``) ; rien ici ne connaît un jeu de données.

``demande_les_deux`` lit des mots, sans appel au modèle : une tournure qu'elle ne reconnaît pas
reçoit la prédiction seule, comme avant.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from data_analyst_agent.agents.inference.predict import Prediction
from data_analyst_agent.agents.inference.registry import ModelEntry
from data_analyst_agent.agents.retrieval.etapes import interroge
from data_analyst_agent.agents.retrieval.sql import QueryResult, SchemaInfo

_PREDIT = re.compile(r"\bpr[ée]di|\bmodèles?\b", re.IGNORECASE)
# Juger la prédiction, c'est demander la réalité avec elle.
_REALITE = re.compile(
    r"\br[ée]el|\bréalité|\bvraiment\b|\ben vrai\b|\bvérité\b|\btromp|\bfait(?:-il)? erreur"
    r"|\b(?:a|avait|ait)(?:-t)?(?:[- ]ils?)? raison\b|\bcorrectement\b|\best arrivée?s?\b"
    r"|\bpr[ée]di\w*(?:-t)?(?:-ils?)? (?:bien|juste)\b|\bretrouve",
    re.IGNORECASE,
)
_IMPERATIF = re.compile(r"^(?:donne|affiche|montre|liste|indique|rappelle)", re.IGNORECASE)
# « et avec quelle probabilité ? » interroge encore la prédiction.
_SUR_LA_PREDICTION = re.compile(r"probabilit|confiance|certitude|chance|raison", re.IGNORECASE)
# « quand je te donne un âge » pose une condition ; « , qui voyageait seul » décrit.
_SUBORDONNEE = re.compile(r"^(?:quand|qui|où)\b", re.IGNORECASE)
_PROPOSITIONS = re.compile(r"\s*[;:?!,]\s*(?:(?:et|puis)\s+)?|\.\s+|\s+(?:et|puis)\s+")

CONSIGNE = (
    "\nLa demande porte aussi sur des données réelles : ajoute au SELECT chaque autre colonne "
    "qu'elle réclame. Si aucune colonne de la source ne porte une donnée réclamée, écris "
    "`NULL AS <son nom>`. Renvoie les lignes elles-mêmes, sans les compter. La prédiction est "
    "calculée ensuite, à partir de ces lignes : n'écris rien pour elle."
)


def demande_les_deux(question: str) -> bool:
    """La question demande-t-elle une prédiction ET une donnée réelle ?"""
    question = question.replace("\u2019", "'")
    if not _PREDIT.search(question):
        return False
    if _REALITE.search(question):
        return True
    return any(
        len(p.split()) > 2
        and (interroge(p) or _IMPERATIF.match(p))
        and not _PREDIT.search(p)
        and not _SUR_LA_PREDICTION.search(p)
        and not (_SUBORDONNEE.match(p) and (rang or p.lower().startswith("quand")))
        for rang, p in enumerate(_PROPOSITIONS.split(question))
    )


def colonne_reelle(schema: SchemaInfo, cible: str) -> str | None:
    """``table.colonne`` qui porte la cible du modèle ; ``None`` si aucune ou plusieurs."""
    trouvees = [
        f"{table.name}.{colonne.name}"
        for table in schema.tables
        for colonne in table.columns
        if colonne.name.lower() == cible.lower()
    ]
    return trouvees[0] if len(trouvees) == 1 else None


def consigne(colonne: str | None, cible: str) -> str:
    """Ce qu'on ajoute à la consigne SQL pour lire aussi le réel."""
    return (f"\nAjoute aussi : {colonne} AS {cible}." if colonne else "") + CONSIGNE


def _vide(valeur: Any) -> bool:
    return valeur is None or valeur != valeur or str(valeur).strip() == ""  # NaN != NaN


def _en_clair(valeur: Any, labels: dict[str, str]) -> str:
    """La valeur lue, sous le libellé du modèle quand elle est l'un de ses codes ou libellés."""
    entier = isinstance(valeur, bool | float) and valeur == int(valeur)
    texte = str(int(valeur)) if entier else str(valeur).strip()
    connus = {libelle.lower(): libelle for libelle in labels.values()}
    return labels.get(texte) or connus.get(texte.lower(), texte)


def _verdict(reel: str, prediction: Prediction, labels: dict[str, str]) -> str:
    if prediction.task == "regression":
        try:
            return f" — écart avec la prédiction : {abs(float(reel) - float(prediction.value)):.4g}"
        except ValueError:
            return ""
    predit = prediction.label or str(prediction.value)
    if labels and reel not in labels.values():
        return " — le modèle ne connaît pas cette valeur, pas de comparaison"
    return f" — la prédiction est {'juste' if reel == predit else 'fausse'}"


def constat(
    entree: ModelEntry,
    source: str,
    colonne: str | None,
    lu: QueryResult,
    predictions: list[Prediction | None],
) -> str:
    """Ce que la source dit des lignes prédites, ou ce qui manque pour le dire."""
    cible, labels = entree.target, entree.labels or {}
    noms = [str(c).lower() for c in lu.columns]
    une_ligne = len(lu.rows) == 1
    if colonne is None:
        dit = (
            f"Donnée réelle absente : la source « {source} » n'a pas une colonne « {cible} » "
            "à comparer à la prédiction."
        )
    elif cible.lower() not in noms:
        dit = f"Donnée réelle ({cible}) : non lue par la requête, je ne peux pas comparer."
    else:
        rang = noms.index(cible.lower())
        reels = [None if _vide(r[rang]) else _en_clair(r[rang], labels) for r in lu.rows]
        if une_ligne:
            reel, prediction = reels[0], predictions[0]
            verdict = _verdict(reel, prediction, labels) if reel and prediction else ""
            dit = f"Donnée réelle ({cible}) : {reel or 'vide pour cette ligne'}{verdict}."
        else:
            dit = _constat_du_lot(entree, reels, predictions)
    if not une_ligne:
        return dit
    ligne = ", ".join(
        f"{nom} : {'vide ou absent de la source' if _vide(valeur) else valeur}"
        for nom, valeur in zip(lu.columns, lu.rows[0], strict=True)
    )
    return f"{dit}\n\nLigne lue — {ligne}."


def _constat_du_lot(
    entree: ModelEntry, reels: list[str | None], predictions: list[Prediction | None]
) -> str:
    connus = [r for r in reels if r is not None]
    paires = [(r, p) for r, p in zip(reels, predictions, strict=True) if r and p]
    tete = f"Donnée réelle ({entree.target}) sur {len(connus)} lignes"
    if not paires:
        return f"{tete} : aucune à comparer à une prédiction."
    if entree.task == "regression":
        try:
            moyenne = sum(map(float, connus)) / len(connus)
            ecart = sum(abs(float(r) - float(p.value)) for r, p in paires) / len(paires)
        except ValueError:
            return f"{tete} : valeurs non numériques, pas de comparaison."
        return f"{tete} — moyenne {moyenne:.4g} ; écart moyen avec la prédiction {ecart:.4g}."
    comptes = ", ".join(f"{v} : {n}" for v, n in Counter(connus).most_common())
    justes = sum(r == (p.label or str(p.value)) for r, p in paires)
    return f"{tete} — {comptes}. La prédiction est juste pour {justes} ligne(s) sur {len(paires)}."


__all__ = ["colonne_reelle", "consigne", "constat", "demande_les_deux"]

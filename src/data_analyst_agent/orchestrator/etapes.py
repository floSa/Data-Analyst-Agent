"""Une question à plusieurs calculs, posée étape par étape — et elle seule.

« Quel entrepôt a le plus de sorties, et quel produit en sort le plus ? » tenait dans une
seule requête, et la seconde moitié perdait sa restriction : le produit était cherché dans
tous les entrepôts. Demander une requête par étape à TOUTES les questions a été essayé et
rejeté : une question simple sur deux n'était plus calculée (docs/releve-de-livraison.md).

Seule une question qui interroge plusieurs fois est donc découpée. Le découpage est du
code, et les étapes sont les mots de l'utilisateur : confié au modèle, il perdait la moitié
de la demande (une part devenait une somme, « fabriqué » devenait « vendu »). Une question
simple suit le chemin habituel, au caractère près, sans appel de plus.

Chaque étape passe par l'agent SQL habituel, avec ses contrôles, et reçoit ce que les
précédentes ont établi : c'est ce qui dit qui est « il » dans « qu'achète-t-il ? ».
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from data_analyst_agent.agents.retrieval.agent import RetrievalResult
from data_analyst_agent.orchestrator.recit import sans_le_recit_des_etapes

ETAPES_MAX = 4
ETAPE_NON_ABOUTIE = "Cette étape n'a pas abouti : aucune requête n'a pu être exécutée."

# Ce qui PEUT séparer deux demandes ; `_est_une_demande` tranche.
_SEPARATION = re.compile(r"\s*[;?,]\s*(?:(?:et|puis)\s+)?|\s+(?:et|puis)\s+", re.IGNORECASE)
# Un mot interrogatif en tête, avec sa préposition (« à quel rang »), ou un verbe suivi de
# son sujet (« ses arrêts durent-ils »).
_EN_TETE = re.compile(
    r"^(?:(?:à|de|dans|pour|par|avec|sur|en|chez|depuis)\s+)?"
    r"(?:quel(?:le)?s?|lequel|laquelle|lesquel(?:le)?s|combien|comment|quand|qui|où|qu')(?!\w)",
    re.IGNORECASE,
)
_UN_SEUL = re.compile(r"^(?:\w+\s+)?(?:quel|quelle|lequel|laquelle|qui)\b", re.IGNORECASE)
_INVERSION = re.compile(r"\w-(?:t-)?(?:ils?|elles?|on|nous)\b", re.IGNORECASE)
_RELATIF = re.compile(r"^(qui|où)\b", re.IGNORECASE)
_PARMI = re.compile(r"^parmi\s+", re.IGNORECASE)
# Une figure ou un test statistique demande du code, pas une suite de requêtes.
_CODE_DEMANDE = re.compile(
    r"\b(?:graph|courbe|histogramme|diagramme|camembert|nuage|trace|dessine|visualis|figure"
    r"|corrélation|régression|anova|khi|acp|test)",
    re.IGNORECASE,
)


# La forme de requête qui rend une seconde étape juste, donnée seulement quand ses mots la
# réclament. Données toutes à la fois, elles se mélangeaient : un RANK() dans un calcul de part,
# et dix erreurs de GROUP BY de suite.
_FORMES = (
    (
        re.compile(r"\b(?:part|parts|pourcentage|proportion)\b", re.IGNORECASE),
        "Une part est un pourcentage du total, en une seule ligne et sans GROUP BY : "
        "100.0 * SUM(CASE WHEN <ce qui est établi> THEN mesure ELSE 0 END) / SUM(mesure). "
        "Ce qui est établi ne va PAS dans le WHERE : le total y serait réduit.",
    ),
    (
        re.compile(r"\b(?:rang|place|position)\b", re.IGNORECASE),
        "Un rang se calcule sur TOUS les éléments, puis on garde la ligne cherchée : "
        "SELECT * FROM (SELECT nom, SUM(mesure) AS total, RANK() OVER (ORDER BY SUM(mesure) "
        "DESC) AS rang FROM … GROUP BY nom) t WHERE nom = <ce qui est établi>.",
    ),
    (
        re.compile(r"\b(?:dépass\w+|plus|moins|supérieur\w*|inférieur\w*)\b", re.IGNORECASE),
        "S'il s'agit de comparer à une moyenne ou à un ensemble, rends les deux valeurs en une "
        "seule ligne : AVG(CASE WHEN <ce qui est établi> THEN mesure END), AVG(mesure). Ce qui "
        "est établi ne va PAS dans le WHERE : l'ensemble y serait réduit.",
    ),
)


class EtapeFaite(BaseModel):
    question: str
    resultat: RetrievalResult

    @property
    def vide(self) -> bool:
        """Rien d'établi : les étapes suivantes n'auraient aucune base."""
        r = self.resultat.result
        return r is None or not r.rows or all(v is None for ligne in r.rows for v in ligne)


def _est_une_demande(morceau: str, avant: str) -> bool:
    """Ce morceau pose-t-il une question à lui seul ?

    « et qui se vendent le moins » prolonge « les produits qui coûtent cher » : un « qui »
    ou un « où » déjà employé avant est lu comme un relatif, pas comme une question.
    """
    relatif = _RELATIF.match(morceau)
    if relatif and re.search(rf"\b{relatif[1]}\b", avant, re.IGNORECASE):
        return False
    return bool(_EN_TETE.match(morceau) or _INVERSION.search(morceau))


def decouper(question: str) -> list[str]:
    """Les étapes de la question, dans ses propres mots — [] si elle n'en demande qu'une."""
    if _CODE_DEMANDE.search(question):
        return []
    etapes: list[str] = []
    debut = 0  # où commence l'étape en cours
    posee = False  # l'étape en cours interroge-t-elle déjà ?
    bornes = [(0, 0), *(m.span() for m in _SEPARATION.finditer(question))]
    for (fin, reprise), suivante in zip(bornes, [*bornes[1:], (len(question), 0)], strict=True):
        morceau = question[reprise : suivante[0]].strip()
        if not morceau:
            continue
        if _est_une_demande(morceau, question[:fin]):
            en_cours = question[debut:fin].strip()
            if posee:
                etapes.append(en_cours)
                debut = reprise
            elif _PARMI.match(en_cours):
                # « Parmi nos cinq meilleurs clients, lequel… » : les trouver d'abord.
                etapes.append("Quels sont " + _PARMI.sub("", en_cours))
                debut = reprise
            posee = True
    etapes.append(question[debut:].strip())
    # Un mot seul (« où et quand ? ») n'est pas une étape.
    if not 1 < len(etapes) <= ETAPES_MAX or any(len(e.split()) < 2 for e in etapes):
        return []
    return [f"{e[0].upper()}{e[1:].rstrip(' ?.')} ?" for e in etapes]


def deja_etabli(question: str, etape: str, faites: list[EtapeFaite]) -> str:
    """Ce qu'une étape reçoit des précédentes : leurs réponses et leurs tableaux."""
    if not faites:
        return ""
    blocs = [
        # La phrase avec le tableau : elle dit « septembre 2025 » là où il porte « 2025-09-01 ».
        f"{rang}. {faite.question}\n{faite.resultat.summary}\n{faite.resultat.result.to_markdown()}"
        for rang, faite in enumerate(faites, start=1)
    ]
    return (
        f"Question d'ensemble : {question}\n\n"
        "Déjà établi par les étapes précédentes, à reprendre tel quel :\n\n"
        + "\n\n".join(blocs)
        + "\n\nRéponds maintenant à la seule étape ci-dessous. Ses mots « il », « elle », "
        "« en », « ce », « son » désignent ce qui est établi : ta requête doit le nommer.\n"
        + "".join(f"- {forme}\n" for motif, forme in _FORMES if motif.search(etape))
        + "\nÉtape : "
    )


def a_reprendre(faites: list[EtapeFaite]) -> list[str]:
    """Les noms et codes établis par la dernière étape, sur sa première ligne.

    Seulement si elle demandait UN élément : « quels clients dépassent la moyenne ? » en
    établit plusieurs, et la suite peut les reprendre sans en nommer aucun. Les textes
    seulement : un nombre ou une date s'écrit de trop de façons dans une requête pour
    qu'on sache dire qu'il y manque.
    """
    if not faites or not _UN_SEUL.match(faites[-1].question):
        return []
    premiere = faites[-1].resultat.result.rows[0]
    return [
        v
        for v in premiere
        if isinstance(v, str) and re.search(r"[^\W\d]", v) and not re.match(r"\d{4}-\d\d", v)
    ]


def rediger(faites: list[EtapeFaite], prevues: list[str]) -> str:
    """La réponse, étape par étape : ce qui est établi, et ce qui n'a pas pu l'être.

    Assemblée par le code et non reformulée par le modèle : chaque chiffre reste sous la
    question à laquelle il répond, et une étape sans résultat se voit.
    """
    blocs = []
    for rang, faite in enumerate(faites, start=1):
        dit = [f"**{rang}. {faite.question}**", sans_le_recit_des_etapes(faite.resultat.summary)]
        if not faite.resultat.grounded:
            dit[1] = "Je n'ai pas interrogé la source pour cette étape : je ne peux rien affirmer."
        elif faite.resultat.result is not None and faite.vide:
            dit[1] = "Aucune donnée ne correspond : la requête n'a rien retourné."
        if faite.resultat.avertissement:
            dit.append(faite.resultat.avertissement)
        blocs.append("\n\n".join(dit))
    restantes = prevues[len(faites) :]
    if restantes:
        blocs.append(
            "Je m'arrête ici : sans résultat à cette étape, je ne peux pas répondre à la suite — "
            + " ; ".join(f"« {q} »" for q in restantes)
        )
    return "\n\n".join(blocs)

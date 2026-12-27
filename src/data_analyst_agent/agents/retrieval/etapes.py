"""Une question qui enchaîne deux calculs : chacun a sa requête, et le premier devient une table.

« Quel entrepôt a le plus de sorties, et quel produit en sort le plus ? » donnait le bon entrepôt,
puis le produit le plus sorti de TOUS les entrepôts. Relu sur 71 réponses manquées, le défaut a
trois formes : une seule requête pour deux calculs, un premier résultat perdu en route, un dernier
calcul (une part, un rang) jamais écrit.

- ``decouper`` rend les demandes, dans les mots de l'utilisateur et sans appel au modèle ;
- ``avec_les_etapes`` rend lisible sous ``etape_1`` le résultat d'une requête réussie, recalculé par
  la base et non recopié ;
- ``ce_qui_manque`` dit, avant de servir, quelle demande n'a pas été calculée.

Donner la consigne à toutes les questions a déjà été essayé et rejeté (docs/releve-de-livraison.md).
Une question simple, ou deux demandes qui ne dépendent pas l'une de l'autre, ne changent en rien.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from data_analyst_agent.agents.retrieval.sql import QueryResult

DEMANDES_MAX = 4

# Ce qui PEUT séparer deux demandes ; `_est_une_demande` tranche.
_SEPARATION = re.compile(r"\s*[;?,]\s*(?:(?:et|puis)\s+)?|\s+(?:et|puis)\s+", re.IGNORECASE)
# Un mot interrogatif en tête, avec sa préposition (« à quel rang »), ou un verbe suivi de son sujet
# (« ses arrêts durent-ils »).
_EN_TETE = re.compile(
    r"^(?:(?:à|de|dans|pour|par|avec|sur|en|chez|depuis)\s+)?"
    r"(?:quel(?:le)?s?|lequel|laquelle|lesquel(?:le)?s|combien|comment|quand|qui|où)(?!\w)|^qu'",
    re.IGNORECASE,
)
# « et ses arrêts durent-ils », pas « l'atelier Peinture et Finition a-t-il » ni « à Grenoble, nous
# a-t-il », où la même demande continue.
_INVERSION = re.compile(
    r"^(?:(?:son|sa|ses|leurs?|le|la|les|ce|cet|cette|ces|y|en)\s|l'|\w+-)"
    r".*?\w?-(?:t-)?(?:ils?|elles?|on|nous)\b",
    re.IGNORECASE,
)
# « …, et quelle est cette moyenne ? » demande le chiffre du premier calcul, pas un second calcul.
_MEME_CALCUL = re.compile(r"^quel(?:le)?s? (?:est|sont) (?:ce|cet|cette|ces)\b", re.IGNORECASE)
_RELATIF = re.compile(r"^(qui|où)\b", re.IGNORECASE)
_PARMI = re.compile(r"^parmi\s+", re.IGNORECASE)
# « il », « ses », « ce mois-là » : la demande s'appuie sur la réponse à la précédente.
_DEPEND = re.compile(
    r"-(?:t-)?(?:ils?|elles?)\b"
    r"|\b(?:il|elle|son|sa|ses|leurs?|en|y|ces?|cet|cette|lui|eux|lequel|laquelle|ensemble)\b",
    re.IGNORECASE,
)
# Une figure ou un test statistique demande du code, pas une suite de requêtes.
_CODE_DEMANDE = re.compile(
    r"\b(?:graph|courbe|histogramme|diagramme|camembert|nuage|trace|dessine|visualis|figure"
    r"|corrélation|régression|anova|khi|acp|test)",
    re.IGNORECASE,
)
# « Quel entrepôt » vise un seul élément ; « quels clients » en vise plusieurs.
_UN_SEUL = re.compile(r"^(?:\w+\s+)?(?:quel|quelle|lequel|laquelle|qui)\b", re.IGNORECASE)
_PART = re.compile(r"\b(?:parts?|pourcentage|proportion|pour cent|taux)\b", re.IGNORECASE)
_RANG = re.compile(r"\b(?:rang|place|position)\b", re.IGNORECASE)
_SUPERLATIF = re.compile(r"\b(?:le|la|les) (?:plus|moins|mieux|meilleure?s?)\b", re.IGNORECASE)
_NON_TROUVE = re.compile(
    r"n'(?:existe|y a|est pas|a pas|ont pas)|ne (?:contient|porte|figure|couvre|comporte)|aucun"
    r"|absent|introuvable|impossible|indisponible|manqu",
    re.IGNORECASE,
)

CONSIGNE = """

Cette question enchaîne {nombre} demandes, à traiter une par une, avec une requête run_sql chacune :
{demandes}
Commence par la requête de la demande 1, seule. Son résultat devient une table, `etape_1`, que
tes requêtes suivantes lisent comme les autres : `JOIN etape_1 ...`, ou
`WHERE x = (SELECT x FROM etape_1)`.
{formes}Réponds quand toutes les demandes sont calculées, avec le résultat de chacune. Si la source
ne porte pas ce qu'une demande cherche, dis-le pour elle et réponds aux autres."""
# Données seulement quand la question les réclame : toutes ensemble, elles se mélangeaient.
_FORME_PART = (
    "Une part se calcule : 100.0 * (la somme pour etape_1) / (la même somme sur TOUT). Le total ne "
    "se limite pas à etape_1.\n"
)
_FORME_RANG = (
    "Un rang se calcule sur TOUS les éléments, RANK() OVER (ORDER BY ... DESC) dans une "
    "sous-requête, puis on garde la ligne de etape_1.\n"
)
REPONSE_INCOMPLETE = (
    "Réponse refusée : {manque}\nAppelle run_sql pour ce calcul, puis réponds avec le résultat de "
    "chaque demande."
)


@dataclass(frozen=True)
class Etape:
    nom: str
    sql: str
    resultat: QueryResult

    def pour_le_modele(self, demandes: tuple[str, ...]) -> str:
        """Où le résultat est gardé, et la demande suivante."""
        rang = int(self.nom.removeprefix("etape_"))
        dit = f"Résultat gardé dans la table `{self.nom}` ({', '.join(self.resultat.columns)})."
        if rang >= len(demandes):
            return dit
        if self.resultat.row_count > 1 and _UN_SEUL.match(demandes[rang - 1]):
            dit += (
                f" Elle a {self.resultat.row_count} lignes et la demande {rang} en vise une : "
                "garde celle-là par sa valeur."
            )
        return f"{dit} Demande {rang + 1} : « {demandes[rang]} »"


def demande_du_code(question: str) -> bool:
    """La question veut-elle une figure ou un test statistique ?"""
    return bool(_CODE_DEMANDE.search(question))


def interroge(morceau: str) -> bool:
    """« quel âge avait-il », « le passager a-t-il survécu » : une question à lui seul."""
    return bool(_EN_TETE.match(morceau) or _INVERSION.match(morceau))


def _est_une_demande(morceau: str, avant: str, lien: str) -> bool:
    """Ce morceau pose-t-il une question à lui seul ?

    « et qui se vendent le moins » prolonge « les produits qui coûtent cher » : un « qui » ou un
    « où » déjà employé avant est lu comme un relatif, pas comme une question.
    """
    relatif = _RELATIF.match(morceau)
    if relatif and re.search(rf"\b{relatif[1]}\b", avant, re.IGNORECASE):
        return False
    if _MEME_CALCUL.match(morceau):
        return False
    return bool(
        _EN_TETE.match(morceau)
        or (re.search(r"\b(?:et|puis)\b|^$", lien, re.IGNORECASE) and _INVERSION.match(morceau))
    )


def decouper(question: str) -> tuple[str, ...]:
    """Les demandes enchaînées de la question, dans ses propres mots ; () s'il n'y en a pas."""
    question = question.replace("\u2019", "'")
    if demande_du_code(question):
        return ()
    demandes: list[str] = []
    debut = 0  # où commence la demande en cours
    posee = False  # la demande en cours interroge-t-elle déjà ?
    bornes = [(0, 0), *(m.span() for m in _SEPARATION.finditer(question))]
    for (fin, reprise), suivante in zip(bornes, [*bornes[1:], (len(question), 0)], strict=True):
        morceau = question[reprise : suivante[0]].strip()
        if not morceau or not _est_une_demande(morceau, question[:fin], question[fin:reprise]):
            continue
        en_cours = question[debut:fin].strip()
        if posee:
            demandes.append(en_cours)
            debut = reprise
        elif _PARMI.match(en_cours):
            # « Parmi nos cinq meilleurs clients, lequel… » : les trouver d'abord.
            demandes.append("Quels sont " + _PARMI.sub("", en_cours))
            debut = reprise
        posee = True
    demandes.append(question[debut:].strip())
    # Un mot seul (« où et quand ? ») n'est pas une demande.
    if not 1 < len(demandes) <= DEMANDES_MAX or any(len(d.split()) < 2 for d in demandes):
        return ()
    if not any(_DEPEND.search(d) for d in demandes[1:]):
        return ()
    return tuple(f"{d[0].upper()}{d[1:].rstrip(' ?.')} ?" for d in demandes)


def consigne(demandes: tuple[str, ...]) -> str:
    """Ce que le modèle lit sous la question ("" si elle n'enchaîne rien)."""
    if not demandes:
        return ""
    suite = " ".join(demandes[1:])
    return CONSIGNE.format(
        nombre=len(demandes),
        demandes="\n".join(f"{rang}. {d}" for rang, d in enumerate(demandes, 1)),
        formes=(_FORME_PART if _PART.search(suite) else "")
        + (_FORME_RANG if _RANG.search(suite) else ""),
    )


def avec_les_etapes(query: str, etapes: list[Etape]) -> str:
    """La requête, précédée de la définition des étapes qu'elle lit.

    Le résultat passe par la base, avec ses types et toutes ses lignes, et le SQL montré à
    l'utilisateur s'exécute tel quel.
    """
    definitions = [
        f"{e.nom} AS (\n{e.sql}\n)"
        for e in etapes
        if re.search(rf"\b{e.nom}\b", query, re.IGNORECASE)
        # Le modèle peut écrire la sienne sous ce nom : c'est alors elle qui vaut.
        and not re.search(rf"\b{e.nom}\s+AS\s*\(", query, re.IGNORECASE)
    ]
    if not definitions:
        return query
    en_tete = re.match(r"\s*WITH\s+(RECURSIVE\s+)?", query, re.IGNORECASE)
    if en_tete is None:
        return f"WITH {', '.join(definitions)}\n{query}"
    recursif = "RECURSIVE " if en_tete[1] else ""
    return f"WITH {recursif}{', '.join(definitions)},\n{query[en_tete.end() :]}"


def garder(query: str, resultat: QueryResult, etapes: list[Etape]) -> Etape | None:
    """Range un résultat sous le nom suivant, sauf s'il est vide."""
    if not resultat.rows or all(v is None for ligne in resultat.rows for v in ligne):
        return None
    # Un « ; » casserait la parenthèse qui entourera la requête.
    etape = Etape(f"etape_{len(etapes) + 1}", query.strip().rstrip("; \n"), resultat)
    etapes.append(etape)
    return etape


def ce_qui_manque(demandes: tuple[str, ...], etapes: list[Etape], reponse: str) -> str:
    """La demande restée sans calcul, dite au modèle ("" si rien ne manque, ou dans le doute).

    Une seule requête répond souvent aux deux demandes, et bien : ce n'est pas un défaut en soi.
    """
    if not demandes or not etapes or _NON_TROUVE.search(reponse):
        return ""
    premiere, derniere = demandes[0], demandes[-1]
    lues = [lue for e in etapes if (lue := _lire(e.sql)) is not None]
    if len(lues) < len(etapes):
        return ""
    if len(etapes) == 1 and _SUPERLATIF.search(derniere) and _melange_deux_classements(lues[0]):
        return (
            "ta requête regroupe selon deux critères à la fois : sa première ligne n'est ni la "
            f"réponse à « {premiere} », ni celle à « {derniere} ». Calcule d'abord la première, "
            "seule, puis la seconde pour elle."
        )
    if _PART.search(derniere) and not any(lue.find(exp.Div, exp.Avg) for lue in lues):
        return f"« {derniere} » attend un rapport, et aucune requête n'en calcule."
    if _RANG.search(derniere) and not any(lue.find(exp.Window, exp.Count) for lue in lues):
        return f"« {derniere} » attend un rang, et aucune requête n'en calcule."
    return _etape_perdue(demandes, etapes, lues)


def _lire(sql: str) -> exp.Expression | None:
    try:
        return sqlglot.parse_one(sql)
    except sqlglot.errors.SqlglotError:
        return None


def _melange_deux_classements(lue: exp.Expression) -> bool:
    """« GROUP BY client, produit ... LIMIT 1 » : le plus gros couple, pas le meilleur client."""
    groupe, limite = lue.args.get("group"), lue.args.get("limit")
    return (
        groupe is not None
        and limite is not None
        and len(list(lue.find_all(exp.Select))) == 1
        # Le code et le libellé d'un même objet viennent de la même table.
        and len({c.table for c in groupe.find_all(exp.Column)}) > 1
    )


def _etape_perdue(
    demandes: tuple[str, ...], etapes: list[Etape], lues: list[exp.Expression]
) -> str:
    """Les requêtes d'après ignorent-elles toutes ce que la première a établi ?

    Seulement quand on peut le savoir : une première demande au singulier, dont le résultat porte
    un nom ou un code, et des requêtes sans sous-requête (elles pourraient y refaire l'étape).
    """
    if len(etapes) == 1 or not _UN_SEUL.match(demandes[0]):
        return ""
    etablis = [v for v in etapes[0].resultat.rows[0] if isinstance(v, str) and _est_un_nom(v)]
    if not etablis:
        return ""
    for etape, lue in zip(etapes[1:], lues[1:], strict=True):
        # Dans la requête, ou sur la première ligne de son résultat.
        vu = f"{etape.sql} {etape.resultat.rows[0]}".lower().replace("''", "'")
        if len(list(lue.find_all(exp.Select))) > 1 or any(v.lower() in vu for v in etablis):
            return ""
    return (
        f"aucune requête ne reprend ce que la demande 1 a établi ({', '.join(etablis)}) : la "
        f"dernière porte sur tout. Joins `etape_1` pour calculer « {demandes[-1]} »."
    )


def _est_un_nom(valeur: str) -> bool:
    """« E-LIL » ou « Lille », pas « 2025-09-01 » : une date s'écrit de trop de façons."""
    return bool(re.search(r"[^\W\d]", valeur)) and not re.match(r"\d{4}-\d\d", valeur)

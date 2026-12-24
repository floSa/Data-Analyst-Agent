"""Une grandeur absente de la source, renommée par un alias — vérifié sur le SQL.

Le défaut : « quel est le salaire moyen des passagers ? » sur le Titanic rendait
``SELECT AVG(Fare) AS salaire_moyen`` et « le salaire moyen est de 32,20 ». C'est le
prix du billet. Rien n'échoue, et l'alias donne au chiffre le nom qu'on attendait.

La propriété : **le premier mot d'un alias est un mot de la question que la source ne
connaît pas** — ni dans ses tables, ses colonnes, ses valeurs, ni dans son dictionnaire.
Un alias dont le mot est connu, ou que la question n'emploie pas, ne dit rien ici.

Ce n'est pas une preuve de faute : « panier moyen » n'est pas un nom de colonne et se
calcule très bien. On ne refuse donc rien : on le fait remarquer une fois au modèle, et
on écrit à l'utilisateur avec quoi le chiffre a été calculé, ce qui est toujours vrai.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from data_analyst_agent.agents.retrieval.sql import SchemaInfo

# Des mots de calcul, pas des grandeurs : « total_ventes » parle de ventes. Les mots du
# calendrier non plus : un mois se tire toujours d'une date.
_MOTS_DE_CALCUL = {
    *("avg", "count", "sum", "min", "max", "total", "totale", "somme", "nombre", "nbre"),
    *("moyen", "moyenne", "mediane", "taux", "part", "pourcentage", "pourcent", "percent"),
    *("ratio", "rang", "rank", "ecart", "meilleur", "meilleure"),
    *("jour", "semaine", "mois", "trimestre", "annee", "date", "periode"),
}
_LONGUEUR_DU_RADICAL = 5


@dataclass(frozen=True)
class Renommage:
    mot: str
    alias: str
    expression: str

    def pour_le_modele(self) -> str:
        return (
            f"REMARQUE — tu nommes `{self.alias}` le calcul `{self.expression}`, mais "
            f"« {self.mot} » n'apparaît nulle part dans cette source. Si ce calcul mesure "
            f"AUTRE CHOSE que « {self.mot} », ne le présente pas sous ce nom : réponds que "
            f"« {self.mot} » n'est pas dans les données, puis dis ce que tu as mesuré. "
            f"S'il s'agit bien de la même grandeur sous un autre nom, réponds normalement."
        )

    def pour_l_utilisateur(self) -> str:
        return (
            f"À noter : « {self.mot} » n'est pas un nom de cette source. "
            f"`{self.alias}` est calculé avec `{self.expression}`."
        )


def _mots(texte: str) -> list[str]:
    plat = unicodedata.normalize("NFKD", texte.lower())
    return re.findall(r"[a-z]{3,}", "".join(c for c in plat if not unicodedata.combining(c)))


def _radicaux(texte: str) -> set[str]:
    return {mot[:_LONGUEUR_DU_RADICAL] for mot in _mots(texte)}


def grandeur_renommee(
    sql: str, question: str, schema: SchemaInfo, dictionnaire: str = ""
) -> Renommage | None:
    """Le premier alias qui donne à un calcul un nom que la source ignore, ou ``None``."""
    try:
        arbre = sqlglot.parse_one(sql)
    except sqlglot.errors.SqlglotError:
        return None
    connus = _radicaux(f"{schema.to_prompt()} {dictionnaire}")
    demandes = _radicaux(question)
    for alias in arbre.find_all(exp.Alias):
        mots = [m for m in _mots(alias.alias) if m not in _MOTS_DE_CALCUL]
        if not mots or not alias.this.find(exp.Column):
            continue
        if isinstance(alias.this.unnest(), exp.Predicate | exp.Case):
            continue  # « depasse_la_moyenne » : un oui ou non, pas une grandeur
        radical = mots[0][:_LONGUEUR_DU_RADICAL]
        if radical in demandes and radical not in connus:
            return Renommage(mots[0], alias.alias, alias.this.sql())
    return None

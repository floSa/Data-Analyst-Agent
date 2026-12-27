"""La question compte des objets, la requête compte les lignes d'une table qui les répète.

« Quelle part des commandes comporte le VEL-01 ? » servait ``COUNT(*) FILTER (...) * 100.0 /
COUNT(*) FROM lignes_commande`` : 8,4 % des lignes, au lieu de 21,7 % des commandes. Le calcul est
cohérent ; seule la question dit qu'il est faux.

Le contrôle rapproche trois faits, sans modèle :

- l'objet nommé là où la question compte (« combien de… », « part des… », « le plus de… ») ;
- la colonne qui l'identifie dans la requête (``commande_id`` pour « commandes ») ;
- la base : sur ces lignes et ces groupes, cette colonne se répète-t-elle vraiment ?

**Dans le doute, rien** : deux choses comptées dans la question, une moyenne, un objet qu'aucune
colonne n'identifie, un regroupement par objet, un comptage juste ailleurs dans la requête, une
fenêtre, une requête que l'analyseur refuse.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from data_analyst_agent.agents.retrieval.etapes import Etape
from data_analyst_agent.agents.retrieval.sql import DatabaseAdapter, SchemaInfo
from data_analyst_agent.agents.retrieval.verification import _descendre, sources_de_la_portee

_PART = r"(?:pourcentages?|parts?|proportions?|pour cent|%)"
_DE = r"(?:de l'ensemble des|de toutes les|de tous les|des|du|de la|de l'|de|d')"
_COMPTE = re.compile(
    rf"\b(?:combien|nombre(?: total)?|le (?:plus|moins)|{_PART})\s+{_DE}\s*"
    r"(?:(?:nos|vos|ces|ses|leurs|\d+)\s+)*(\w+)"
)
_PARMI = re.compile(r"\bparmi\s+(?:(?:toutes|tous|les|nos|vos|ces|ses|\d+)\s+)+(\w+)")
_EST_UNE_PART = re.compile(rf"\b{_PART}")
_MOYENNE = re.compile(r"\bmoyen")
# Ce qui, à côté du nom de l'objet, fait d'une colonne son identifiant.
_IDENTIFIE = {"id", "code", "numero", "nom", "libelle"}
_ETAPE = re.compile(r"\betape_\d+\b", re.IGNORECASE)
_DIALECTES = {"postgresql": "postgres"}


@dataclass(frozen=True)
class ObjetRepete:
    objet: str
    colonne: str
    lignes: int
    distincts: int
    part: bool

    def pour_le_modele(self) -> str:
        c = self.colonne
        forme = (
            f"`COUNT(DISTINCT CASE WHEN <condition> THEN {c} END) * 100.0 / COUNT(DISTINCT {c})`, "
            "la condition dans le numérateur seul et pas dans le WHERE"
            if self.part
            else f"`COUNT(DISTINCT {c})`"
        )
        return (
            f"REMARQUE — la question compte des {self.objet}, ta requête compte des lignes où un "
            f"même `{c}` revient plusieurs fois ({self.lignes} lignes pour {self.distincts} "
            f"{self.objet}). Compte chacun une fois : {forme}. Rappelle run_sql avant de répondre."
        )

    def pour_l_utilisateur(self) -> str:
        return (
            f"Avertissement sur ce calcul : la requête compte des lignes et non des {self.objet} "
            f"({self.lignes} lignes pour {self.distincts} {self.objet})."
        )


def objet_repete(
    question: str,
    sql: str,
    adapter: DatabaseAdapter,
    demandes: tuple[str, ...] = (),
    etapes: list[Etape] | None = None,
) -> ObjetRepete | None:
    """Le comptage de lignes que la question voulait par objet, ou ``None``."""
    # « Parmi les clients de janvier, quel pourcentage… » : un seul objet, découpé en deux demandes.
    if demandes and not _PARMI.search(_a_plat(question)):
        lit_une_etape = bool(_ETAPE.search(sql))
        if etapes and not lit_une_etape:
            return None  # la première demande refaite, ou la suivante : on ne sait pas
        question = " ".join(demandes[1:]) if lit_une_etape else demandes[0]
    objet = objet_compte(question)
    if not objet:
        return None
    dialecte = _DIALECTES.get(adapter.dialect, adapter.dialect)
    try:
        arbre = sqlglot.parse_one(sql, dialect=dialecte)
    except Exception:  # SQL ou dialecte inconnu de l'analyseur : rien à ajouter
        return None
    part = bool(_EST_UNE_PART.search(_a_plat(question)))
    racine, schema = _singulier(objet), adapter.schema()
    juste = any(_compte_l_objet(c, racine) for c in arbre.find_all(exp.Count))
    suspects: list[tuple[exp.Expression, ObjetRepete]] = []
    for select in arbre.find_all(exp.Select):
        comptages = list(_comptages_de_lignes(select))
        if not comptages or _dans_une_etape(select):
            continue
        colonne = _identifiant(select, racine, schema)
        if colonne is None:
            # Les lignes d'une sous-requête peuvent être les objets eux-mêmes.
            juste |= any(not _table_reelle(s, schema) for s in sources_de_la_portee(select))
            continue
        mesure = _mesurer(select, colonne, adapter, dialecte)
        if mesure is None:
            return None
        lignes, distincts, le_plus = mesure
        if select.args.get("group") and le_plus < 2:
            continue  # un groupe par objet : on compte ce que chacun contient
        if lignes == distincts:
            juste = True
            continue
        vu = ObjetRepete(objet, colonne.sql(), lignes, distincts, part)
        suspects += [(c, vu) for c in comptages]
    for comptage, vu in suspects:
        if not juste or (part and comptage.find_ancestor(exp.Div)):
            return vu
    return None


def objet_compte(question: str) -> str:
    """Le nom de ce que la question compte, "" si elle en compte plusieurs ou une moyenne."""
    plat = _a_plat(question)
    if _MOYENNE.search(plat):
        return ""
    objets = _COMPTE.findall(plat) or _PARMI.findall(plat)
    return objets[0] if len({_singulier(o) for o in objets}) == 1 else ""


def _a_plat(texte: str) -> str:
    nu = unicodedata.normalize("NFKD", texte.lower().replace("\u2019", "'"))
    return "".join(c for c in nu if not unicodedata.combining(c))


def _singulier(mot: str) -> str:
    return _a_plat(mot).rstrip("sx")


def _designe(colonne: str, racine: str) -> bool:
    mots = {_singulier(m) for m in colonne.split("_")}
    return racine in mots and mots - {racine} <= _IDENTIFIE


def _table_reelle(source: exp.Expression, schema: SchemaInfo):
    if not isinstance(source, exp.Table):
        return None
    return next((t for t in schema.tables if t.name.lower() == source.name.lower()), None)


def _identifiant(select: exp.Select, racine: str, schema: SchemaInfo) -> exp.Column | None:
    """La colonne de cette portée qui identifie l'objet, la clé technique d'abord."""
    trouvees = [
        (not _designe_par_cle(c.name), rang, exp.column(c.name, table=source.alias_or_name))
        for rang, source in enumerate(sources_de_la_portee(select))
        if (table := _table_reelle(source, schema)) is not None
        for c in table.columns
        if _designe(c.name, racine)
    ]
    return min(trouvees, key=lambda t: t[:2])[2] if trouvees else None


def _designe_par_cle(colonne: str) -> bool:
    return colonne.lower().endswith("_id")


def _comptages_de_lignes(select: exp.Select) -> Iterator[exp.Expression]:
    """Les ``COUNT`` sans ``DISTINCT`` et les ``SUM(CASE … THEN 1 ELSE 0 END)`` de la portée."""
    for noeud in (n for e in select.expressions for n in _descendre(e)):
        if isinstance(noeud.parent, exp.Window):
            continue
        if isinstance(noeud, exp.Count) and not isinstance(noeud.this, exp.Distinct):
            yield noeud
        elif isinstance(noeud, exp.Sum) and isinstance(noeud.this, exp.Case):
            valeurs = [b.args["true"] for b in noeud.this.args["ifs"]]
            if all(isinstance(v, exp.Literal) and v.this in ("1", "1.0") for v in valeurs):
                yield noeud


def _compte_l_objet(comptage: exp.Count, racine: str) -> bool:
    return isinstance(comptage.this, exp.Distinct) and any(
        _designe(c.name, racine) for c in comptage.this.find_all(exp.Column)
    )


def _mesurer(
    select: exp.Select, colonne: exp.Column, adapter: DatabaseAdapter, dialecte: str
) -> tuple[int, int, int] | None:
    """Lignes et objets du groupe où ils diffèrent le plus, et le plus d'objets d'un groupe."""
    copie = select.copy()
    for cle in ("order", "limit", "offset", "having", "distinct", "qualify"):
        copie.set(cle, None)
    copie.set(
        "expressions",
        [
            exp.alias_(exp.Count(this=colonne.copy()), "n"),
            exp.alias_(exp.Count(this=exp.Distinct(expressions=[colonne.copy()])), "d"),
        ],
    )
    avant = [
        f"{cte.args['alias'].sql(dialect=dialecte)} AS ({cte.this.sql(dialect=dialecte)})"
        for cte in _tables_deja_definies(select)
    ]
    en_tete = f"WITH {', '.join(avant)} " if avant else ""
    requete = (
        f"{en_tete}SELECT n, d, MAX(d) OVER () FROM ({copie.sql(dialect=dialecte)}) AS o "
        "ORDER BY n - d DESC LIMIT 1"
    )
    try:
        lignes = adapter.run(requete, max_rows=1).rows
    except Exception:  # une vérification n'empêche jamais de servir un résultat
        return None
    return tuple(int(v) for v in lignes[0][:3]) if lignes else None


def _dans_une_etape(noeud: exp.Expression | None) -> bool:
    """La requête d'une demande précédente, recopiée par le code : déjà jugée."""
    while noeud is not None:
        if isinstance(noeud, exp.CTE) and _ETAPE.fullmatch(noeud.alias):
            return True
        noeud = noeud.parent
    return False


def _tables_deja_definies(select: exp.Select) -> Iterator[exp.CTE]:
    """Les ``WITH`` des portées qui enferment celle-ci, jusqu'à elle."""
    noeud = select
    while noeud.parent is not None:
        dedans, noeud = noeud, noeud.parent
        clause = noeud if isinstance(noeud, exp.With) else noeud.args.get("with_")
        if isinstance(clause, exp.With) and clause is not dedans:
            for cte in clause.expressions:
                if cte is dedans:
                    break
                yield cte

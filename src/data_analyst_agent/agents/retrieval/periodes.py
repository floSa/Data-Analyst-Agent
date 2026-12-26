"""La période demandée est-elle dans la source ? Sinon, dire jusqu'où vont les données.

« Notre meilleur client en 2024 ? » sur une source qui commence en 2025 : la requête ne rend rien,
et l'utilisateur lit « vérifie les critères », ou pire, « 0 € en 2024 ». Le relevé des sources
(`faits`) connaît la période, mais ne sert qu'à décrire une source : rien ne la confrontait à la
question. On lit ici les bornes dans la base et on les ajoute à la réponse, sans appel au modèle.

Seules les périodes écrites avec leur ANNÉE sont lues. Dans le doute, silence : une année qu'une
des colonnes de date utilisées couvre, ou qui filtre une colonne d'année (`annee_installation`).
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

import sqlglot
from sqlglot import exp

from data_analyst_agent.agents.retrieval.faits import colonnes_de_date, lire_la_periode
from data_analyst_agent.agents.retrieval.sql import DatabaseAdapter, QueryError

_MOIS = (
    *("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août"),
    *("septembre", "octobre", "novembre", "décembre"),
)
_RANG_DU_MOIS = {m: i for i, m in enumerate(_MOIS, 1)} | {"fevrier": 2, "aout": 8, "decembre": 12}
# Mois de début et de fin, larges : une saison trop courte ferait avertir à tort.
_SAISONS = {"printemps": (3, 6), "été": (6, 9), "ete": (6, 9), "automne": (9, 12)}
_ORDINAUX = {
    **dict.fromkeys(("1er", "premier", "première"), 1),
    **dict.fromkeys(("2e", "2ème", "second", "seconde", "deuxième"), 2),
    **dict.fromkeys(("3e", "3ème", "troisième"), 3),
    **dict.fromkeys(("4e", "4ème", "quatrième", "dernier"), 4),
}
_DUREES = {"trimestre": 3, "t": 3, "semestre": 6, "s": 6}
_PRECISION = (
    rf"(?:(?<!\d )(?<!1er )(?P<mois>{'|'.join(_RANG_DU_MOIS)})"
    rf"|(?P<saison>{'|'.join(_SAISONS)})"
    rf"|(?P<rang>{'|'.join(_ORDINAUX)})\s+(?P<duree>trimestre|semestre)"
    rf"|(?P<sigle>[ts])(?P<numero>[1-4]))\s+(?:de\s+)?(?:l'année\s+)?"
)
# Un nombre à quatre chiffres n'est une année qu'après un mot de temps, et jamais devant un nom de
# chose comptée : « plus de 2000 unités ». Un jour précis est écarté : « l'ancienneté au
# 31 décembre 2025 » est un point de repère, pas une période à trouver dans les données.
_ANNEE = re.compile(
    rf"\b(?:{_PRECISION}|(?P<mot>en|année|an|depuis|avant|début|fin|courant|sur|affaires|CA|exercice"
    r"|semestre|trimestre|(?<!plus )(?<!moins )(?<!près )de|(?<=\d{4} )(?:à|et|ou)"
    r"|entre(?=\s+\d{4}\s+et\s+(?:19|20)\d\d\b))\s+)"
    r"(?P<annee>(?:19|20)\d\d)\b"
    r"(?=\s*(?:$|[^\w\s€%]|(?:et|ou|à|au|aux|par|pour|nous|avec|on|dans|sur|chez|en|a|ont|que|qui"
    r"|était|étaient|seulement|puis|contre|comparé|y|il|elle|le|la|les|tous|toutes|hors)\b))",
    re.IGNORECASE,
)
_COLONNE_D_ANNEE = re.compile(r"ann[ée]e|year|mill[ée]sime", re.IGNORECASE)
# Une facturation mensuelle datée du dernier jour laisse un mois vide en tête sans rien manquer.
_MARGE_EN_JOURS = 31


@dataclass(frozen=True)
class PeriodeDemandee:
    texte: str
    debut: date
    fin: date


def periodes_demandees(question: str) -> list[PeriodeDemandee]:
    """Les périodes que la question nomme avec leur année, dans l'ordre, sans doublon."""
    trouvees: dict[tuple[date, date], PeriodeDemandee] = {}
    for m in _ANNEE.finditer(question):
        annee, premier, dernier = int(m["annee"]), 1, 12
        if m["mois"]:
            premier = dernier = _RANG_DU_MOIS[m["mois"].lower()]
        elif m["saison"]:
            premier, dernier = _SAISONS[m["saison"].lower()]
        elif m["duree"] or m["sigle"]:
            longueur = _DUREES[(m["duree"] or m["sigle"]).lower()]
            rang = int(m["numero"]) if m["numero"] else _ORDINAUX[m["rang"].lower()]
            dernier = min(rang * longueur, 12)
            premier = dernier - longueur + 1
        debut = date(annee, premier, 1)
        fin = date(annee, dernier, calendar.monthrange(annee, dernier)[1])
        texte = m[0][len(m["mot"]) :].strip() if m["mot"] else m[0]
        trouvees.setdefault((debut, fin), PeriodeDemandee(texte, debut, fin))
    return list(trouvees.values())


def _manque(demandee: PeriodeDemandee, debut: date, fin: date, aujourd_hui: date) -> str:
    """« aucune », « partie », ou "" si ces bornes couvrent la période demandée."""
    if demandee.fin < debut or demandee.debut > fin:
        return "aucune"
    en_tete = (debut - demandee.debut).days
    en_queue = (min(demandee.fin, aujourd_hui) - fin).days
    return "partie" if max(en_tete, en_queue) > _MARGE_EN_JOURS else ""


def _colonnes_lues(requetes: list[str]) -> set[str]:
    noms: set[str] = set()
    for sql in requetes:
        try:
            noms |= {c.name.lower() for c in sqlglot.parse_one(sql).find_all(exp.Column)}
        except sqlglot.errors.SqlglotError:
            continue
    return noms


def _en_clair(jour: date) -> str:
    return f"{'1er' if jour.day == 1 else jour.day} {_MOIS[jour.month - 1]} {jour.year}"


def periode_non_couverte(
    question: str,
    adapter: DatabaseAdapter,
    requetes: list[str],
    aujourd_hui: date | None = None,
) -> str:
    """Ce que la source ne couvre pas de la période demandée, bornes à l'appui ("" sinon).

    Les bornes sont celles des colonnes de date que les requêtes ont lues ; si elles n'en ont lu
    aucune, celles de toute la source. Il suffit qu'une colonne couvre la période pour se taire.
    """
    demandees = periodes_demandees(question)
    if not demandees:
        return ""
    lues = _colonnes_lues(requetes)
    schema = adapter.schema()
    noms = {colonne.name.lower() for table in schema.tables for colonne in table.columns}
    if any(_COLONNE_D_ANNEE.search(nom) for nom in lues & noms):
        return ""
    datees = colonnes_de_date(schema)
    bornes: list[tuple[str, date, date]] = []
    for table, colonne in [c for c in datees if c[1].lower() in lues] or datees:
        try:
            lue = lire_la_periode(adapter, table, colonne)
            if lue is not None:
                debut, fin = (date.fromisoformat(b[:10]) for b in (lue.debut, lue.fin))
                bornes.append((colonne, debut, fin))
        except (QueryError, ValueError):
            return ""  # une colonne illisible couvre peut-être la période
    phrases = []
    for demandee in demandees:
        manques = [_manque(demandee, d, f, aujourd_hui or date.today()) for _, d, f in bornes]
        if not manques or not all(manques):
            continue
        fait = "n'est pas dans" if set(manques) == {"aucune"} else "n'est qu'en partie dans"
        colonne, debut, fin = bornes[0]
        phrases.append(
            f"À noter : « {demandee.texte} » {fait} ces données, qui vont du {_en_clair(debut)} "
            f"au {_en_clair(fin)} (`{colonne}`)."
        )
    return "\n\n".join(phrases)

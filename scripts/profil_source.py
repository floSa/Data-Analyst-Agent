"""Ce que les données d'une source PROUVENT, lu en SQL et sans modèle.

Sert à ``brouillon_dictionnaire.py`` et à ``couverture_dictionnaires.py``. Une requête d'agrégats
par table, puis quelques contrôles ciblés : chaque table est lue en entier une dizaine de fois, ce
qui convient à une base d'essai ou à une copie, pas à une table de centaines de millions de lignes
en service.

Aucune valeur ne sort d'une colonne de noms, d'adresses, de courriels ou de téléphones : ni liste,
ni bornes, ni format. Elle se reconnaît à son nom, sinon à la forme de ses valeurs.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from itertools import combinations

from data_analyst_agent.agents.retrieval.sql import (
    MAX_DISTINCT_VALUES,
    ColumnInfo,
    DatabaseAdapter,
    TableInfo,
)

ECHANTILLON = 200
CODES_ENTIERS = 5  # au-delà, un entier est une quantité, pas un code
TOLERANCE = 0.011  # un centime d'arrondi

PERSONNEL = re.compile(
    r"(^|_)(nom|noms|prenom|name|firstname|lastname|surname|fullname|raison|adresse|address|rue"
    r"|street|e?mail|courriel|tel|telephone|phone|mobile|portable|fax|contact|naissance|birth"
    r"|birthdate|dob|iban|rib|nir|secu|salaire|salary)(_|\d|$)"
)
# Un rôle désigne une personne, sauf dans une clé ou un code (`code_client`, `num_agent`).
ROLE = re.compile(
    r"(^|_)(client|customer|patient|responsable|interlocuteur|agent|vendeur|commercial|technicien"
    r"|employe|employee|salarie|manager|gerant|medecin|auteur|author|user|username|utilisateur"
    r"|login|pseudo)(_|$)"
)
COURRIEL = re.compile(r"[^@\s]+@[^@\s]+\.\w+")
TELEPHONE = re.compile(r"\+?[\d .()/-]{9,20}")
PERSONNE = re.compile(  # deux ou trois mots à majuscule
    r"(M\.|Mme|Dr)?\s*[A-ZÀ-Ý][\w'\u2019-]+,?( [A-ZÀ-Ý][\w'\u2019.-]*){1,2}"
)
VIDES_ECRITS = (
    "",
    "-",
    "?",
    "n/a",
    "na",
    "nan",
    "null",
    "none",
    "nd",
    "nc",
    "inconnu",
    "inconnue",
    "unknown",
    "non renseigné",
    "non renseignée",
    "xxx",
)
CLE = re.compile(r"(^|_)(id|code|num|numero|no|ref|reference|key|cle)(_|$)")
# Un prix unitaire ou un taux ne se somme pas : il n'a pas de total à comparer.
TAUX = re.compile(r"(^|_)(prix|price|taux|rate|pct|pourcent\w*|unitaire)(_|$)")
NOMBRE = re.compile(r"INT|NUMERIC|DECIMAL|DOUBLE|FLOAT|REAL|SERIAL", re.I)
DATE = re.compile(r"DATE|TIMESTAMP", re.I)
TEXTE = re.compile(r"CHAR|TEXT|STRING|ENUM", re.I)


def a_plat(nom: str) -> str:
    """``CodeClient`` et ``Numéro`` en ``code_client`` et ``numero``."""
    nu = unicodedata.normalize("NFKD", re.sub(r"([a-z])([A-Z])", r"\1_\2", nom))
    return re.sub(r"\W+", "_", "".join(c for c in nu if not unicodedata.combining(c))).lower()


def cite(nom: str) -> str:
    return '"' + nom.replace('"', '""') + '"'


@dataclass
class Colonne:
    nom: str
    type: str
    genre: str  # nombre, date, texte, autre
    personnelle: bool = False
    vides: int = 0
    distinctes: int = 0
    unique: bool = False
    mini: object = None
    maxi: object = None
    zeros: int = 0
    negatifs: int = 0
    frequentes: list[tuple[str, int]] = field(default_factory=list)
    formes: list[str] = field(default_factory=list)
    # (valeur telle qu'on l'écrit en SQL, nombre de lignes)
    sentinelles: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class Lien:
    colonne: str
    vers: str
    vers_colonne: str
    declare: bool
    orphelines: int = 0  # valeurs sans correspondance


@dataclass
class Table:
    nom: str
    lignes: int
    cle: list[str]
    colonnes: list[Colonne]
    liens: list[Lien] = field(default_factory=list)
    # (mesure, code, valeurs du code où elle est négative, celles où elle est positive)
    signees: list[tuple[str, str, list[str], list[str]]] = field(default_factory=list)
    nulles_pour: list[tuple[str, str, str]] = field(default_factory=list)  # mesure, code, valeur
    taxes: list[tuple[str, str, float | None]] = field(default_factory=list)  # HT, TTC, rapport
    contenu: list[list] = field(default_factory=list)  # petite table de référence, recopiée

    def colonne(self, nom: str) -> Colonne:
        return next(c for c in self.colonnes if c.nom == nom)

    def mesures(self) -> list[Colonne]:
        liees = {lien.colonne for lien in self.liens} | set(self.cle)
        return [
            c
            for c in self.colonnes
            if c.genre == "nombre"
            and not c.personnelle
            and c.nom not in liees
            and not re.search(r"(^|_)(id|num|numero|annee|year)(_|$)", a_plat(c.nom))
        ]


@dataclass
class Total:
    """Une mesure de la table mère comparée à la somme d'une mesure de sa table fille."""

    mere: str
    mesure: str
    fille: str
    detail: str
    differents: int
    compares: int


@dataclass
class Profil:
    tables: list[Table]
    totaux: list[Total] = field(default_factory=list)

    def homonymes(self) -> dict[str, list[str]]:
        """Colonnes de même nom dans plusieurs tables, hors clés de jointure."""
        vues: dict[str, list[str]] = {}
        for t in self.tables:
            for c in t.colonnes:
                vues.setdefault(c.nom, []).append(t.nom)
        joints = {n for t in self.tables for x in t.liens for n in (x.colonne, x.vers_colonne)}
        return {n: ts for n, ts in vues.items() if len(ts) > 1 and n not in joints}


def _lire(adapter: DatabaseAdapter, sql: str, lignes: int = MAX_DISTINCT_VALUES + 1) -> list[list]:
    return adapter.run(sql, max_rows=lignes).rows


def _genre(type_sql: str) -> str:
    for genre, motif in (("date", DATE), ("nombre", NOMBRE), ("texte", TEXTE)):
        if motif.search(type_sql) and "[" not in type_sql:
            return genre
    return "autre"


def est_personnelle(nom: str, valeurs: list[str]) -> bool:
    plat = a_plat(nom)
    if re.search(r"^id_|_id$", plat):
        return False
    if PERSONNEL.search(plat) or (ROLE.search(plat) and not CLE.search(plat)):
        return True
    if any(COURRIEL.search(v) for v in valeurs):
        return True
    pleines = [v for v in valeurs if v.strip()]
    tels = sum(bool(TELEPHONE.fullmatch(v)) and len(re.sub(r"\D", "", v)) >= 9 for v in pleines)
    personnes = sum(bool(PERSONNE.fullmatch(v)) for v in pleines)
    return bool(pleines) and 2 * max(tels, personnes) >= len(pleines)


def formes(valeurs: list[str]) -> list[str]:
    """``CLI-07`` et ``CLI-12`` ont la forme ``CLI-nn`` ; trois formes au plus, sinon rien."""
    trouvees = {re.sub(r"\d", "n", v) for v in valeurs}
    if len(valeurs) < 4 or len(trouvees) > 3 or any(" " in f or "n" not in f for f in trouvees):
        return []
    return sorted(re.sub(r"^nnnn-nn", "AAAA-MM", f) for f in trouvees)


def _profiler_colonnes(adapter: DatabaseAdapter, table: TableInfo) -> tuple[int, list[Colonne]]:
    de = cite(table.name)
    colonnes = [Colonne(c.name, c.type, _genre(c.type)) for c in table.columns]
    champs = ["count(*)"]
    for c in colonnes:
        q = cite(c.nom)
        champs.append(f"count({q})")
        # Un json de Postgres ne se compare pas : seuls ses vides se comptent.
        champs.append(f"count(DISTINCT {q})" if c.genre != "autre" else "0")
        bornes = c.genre in ("nombre", "date")
        champs += [f"min({q})", f"max({q})"] if bornes else ["NULL", "NULL"]
        for signe in ("=", "<"):
            champs.append(
                f"count(CASE WHEN {q} {signe} 0 THEN 1 END)" if c.genre == "nombre" else "0"
            )
    lignes, *reste = _lire(adapter, f"SELECT {', '.join(champs)} FROM {de}")[0]
    for i, c in enumerate(colonnes):
        pleines, c.distinctes, c.mini, c.maxi, c.zeros, c.negatifs = reste[6 * i : 6 * i + 6]
        c.vides = lignes - pleines
        c.unique = lignes > 0 and c.distinctes == lignes
        _detailler(adapter, de, lignes, c)
    return lignes, colonnes


def _detailler(adapter: DatabaseAdapter, de: str, lignes: int, c: Colonne) -> None:
    q = cite(c.nom)
    echantillon: list[str] = []
    if c.genre == "texte":
        lues = _lire(
            adapter,
            f"SELECT DISTINCT {q} FROM {de} WHERE {q} IS NOT NULL LIMIT {ECHANTILLON}",
            ECHANTILLON,
        )
        echantillon = [str(v) for (v,) in lues]
    c.personnelle = est_personnelle(c.nom, echantillon)
    if c.personnelle:
        c.mini = c.maxi = None
        return
    c.formes = formes(echantillon)
    entier = c.genre == "nombre" and "INT" in c.type.upper()
    plafond = MAX_DISTINCT_VALUES if c.genre == "texte" else CODES_ENTIERS if entier else 0
    if 0 < c.distinctes <= plafond and (c.genre == "texte" or lignes >= 10 * c.distinctes):
        c.frequentes = [
            (str(v), n)
            for v, n in _lire(
                adapter,
                f"SELECT {q}, count(*) FROM {de} WHERE {q} IS NOT NULL "
                f"GROUP BY 1 ORDER BY 2 DESC, 1",
            )
        ]
    c.sentinelles = _sentinelles(adapter, de, c)


def _sentinelles(adapter: DatabaseAdapter, de: str, c: Colonne) -> list[tuple[str, int]]:
    """Les valeurs qui ressemblent à une absence de mesure écrite dans la colonne."""
    q = cite(c.nom)

    def combien(condition: str) -> int:
        return _lire(adapter, f"SELECT count(*) FROM {de} WHERE {condition}")[0][0]

    if c.genre == "texte":
        ecrits = ", ".join("'" + v + "'" for v in VIDES_ECRITS)
        lues = _lire(
            adapter,
            f"SELECT {q}, count(*) FROM {de} WHERE lower(trim({q})) IN ({ecrits}) GROUP BY 1",
        )
        return [(f"'{v}'", n) for v, n in lues]
    trouvees = []
    if c.genre == "nombre" and c.mini is not None:
        # Une seule valeur négative, et faite de 1 ou de 9 : -1, -9, -999…
        suspecte = c.negatifs and re.fullmatch(r"-(1|9+)", f"{c.mini:g}")
        if suspecte and combien(f"{q} < 0 AND {q} <> {c.mini:g}") == 0:
            trouvees.append((f"{c.mini:g}", c.negatifs))
        if re.fullmatch(r"9{3,}", f"{c.maxi:.0f}") and c.maxi == int(c.maxi):
            avant = _lire(adapter, f"SELECT max({q}) FROM {de} WHERE {q} < {c.maxi:.0f}")[0][0]
            if avant is not None and c.maxi > 2 * avant:
                trouvees.append((f"{c.maxi:.0f}", combien(f"{q} = {c.maxi:.0f}")))
    if c.genre == "date":
        for borne in {str(v)[:10] for v in (c.mini, c.maxi) if v is not None}:
            if borne == "1970-01-01" or borne <= "1900-01-01" or borne >= "2100":
                trouvees.append((f"'{borne}'", combien(f"CAST({q} AS DATE) = '{borne}'")))
    return trouvees


def _lier(adapter: DatabaseAdapter, infos: list[TableInfo], tables: list[Table]) -> None:
    """Les jointures : déclarées, sinon de même nom et vérifiées dans les données."""
    for info, table in zip(infos, tables, strict=True):
        for fk in info.foreign_keys:
            table.liens.append(Lien(fk.column, fk.ref_table, fk.ref_column, True))
        deja = {lien.colonne for lien in table.liens} | set(info.primary_key)
        for c in table.colonnes:
            if c.nom in deja or c.unique or not c.distinctes or c.genre not in ("nombre", "texte"):
                continue
            for autre in tables:
                cible = next((x for x in autre.colonnes if _se_nomment_pareil(c, autre, x)), None)
                if autre is table or cible is None or not cible.unique:
                    continue
                orphelines = _lire(
                    adapter,
                    f"SELECT count(DISTINCT s.{cite(c.nom)}) FROM {cite(table.nom)} s "
                    f"LEFT JOIN {cite(autre.nom)} d ON d.{cite(cible.nom)} = s.{cite(c.nom)} "
                    f"WHERE d.{cite(cible.nom)} IS NULL AND s.{cite(c.nom)} IS NOT NULL",
                )[0][0]
                if orphelines * 2 < c.distinctes:
                    table.liens.append(Lien(c.nom, autre.nom, cible.nom, False, orphelines))


def _se_nomment_pareil(c: Colonne, autre: Table, cible: Colonne) -> bool:
    if c.genre != cible.genre or c.personnelle or cible.personnelle:
        return False
    # Deux prix égaux ne font pas une jointure : un nombre doit se nommer comme une clé.
    if c.genre == "nombre" and not CLE.search(a_plat(c.nom)):
        return False
    if a_plat(c.nom) == a_plat(cible.nom):
        return a_plat(c.nom) != "id"
    seul = a_plat(autre.nom).rstrip("s")
    return a_plat(cible.nom) == "id" and a_plat(c.nom) in (f"{seul}_id", f"id_{seul}")


def _croiser_les_codes(adapter: DatabaseAdapter, table: Table) -> None:
    """Les mesures dont le signe, ou la nullité, dépend d'un code de la même table."""
    mesures = table.mesures()
    codes = [c for c in table.colonnes if c.genre == "texte" and len(c.frequentes) > 1]
    if not mesures or table.lignes <= MAX_DISTINCT_VALUES:
        return
    for code in codes:
        champs = ", ".join(f"min({cite(m.nom)}), max({cite(m.nom)})" for m in mesures)
        par_valeur = _lire(
            adapter,
            f"SELECT {cite(code.nom)}, {champs} FROM {cite(table.nom)} "
            f"WHERE {cite(code.nom)} IS NOT NULL GROUP BY 1 ORDER BY 1",
        )
        for i, m in enumerate(mesures):
            bornes = [(str(r[0]), r[1 + 2 * i], r[2 + 2 * i]) for r in par_valeur]
            bornes = [b for b in bornes if b[1] is not None]
            moins = [v for v, _, haut in bornes if haut < 0]
            plus = [v for v, bas, haut in bornes if bas >= 0 and haut > 0]
            nulles = [v for v, bas, haut in bornes if bas == haut == 0]
            if moins and plus and len(moins) + len(plus) == len(bornes) and not m.sentinelles:
                table.signees.append((m.nom, code.nom, moins, plus))
            if len(nulles) < len(bornes):
                table.nulles_pour += [(m.nom, code.nom, v) for v in nulles]


def _taxes(adapter: DatabaseAdapter, table: Table) -> None:
    for a, b in combinations([c for c in table.colonnes if c.genre == "nombre"], 2):
        for ht, ttc in ((a.nom, b.nom), (b.nom, a.nom)):
            if "ht" in a_plat(ht).split("_") and re.sub(
                r"(^|_)ttc(_|$)", r"\1ht\2", a_plat(ttc)
            ) == a_plat(ht):
                rapport = f"{cite(ttc)} * 1.0 / {cite(ht)}"
                bas, haut = _lire(
                    adapter,
                    f"SELECT min({rapport}), max({rapport}) FROM {cite(table.nom)} "
                    f"WHERE abs({cite(ht)}) >= 10",
                )[0]
                fixe = bas is not None and haut - bas < 0.002
                table.taxes.append((ht, ttc, round((bas + haut) / 2, 3) if fixe else None))


def _totaux(adapter: DatabaseAdapter, tables: list[Table]) -> list[Total]:
    """La somme des lignes redonne-t-elle le montant porté par la table mère ?"""
    par_nom = {t.nom: t for t in tables}
    totaux = []
    for fille in tables:
        for lien in fille.liens:
            mere = par_nom.get(lien.vers)
            paires = [
                (m.nom, d.nom)
                for m in (mere.mesures() if mere else [])
                for d in fille.mesures()
                if m.distinctes > 1
                and d.distinctes > 1
                and not TAUX.search(a_plat(m.nom))
                and not TAUX.search(a_plat(d.nom))
            ]
            if mere is fille or not paires or mere.lignes < 5:
                continue
            details = list(dict.fromkeys(d for _, d in paires))
            sommes = ", ".join(f"sum({cite(d)}) AS s{i}" for i, d in enumerate(details))
            ecarts = ", ".join(
                f"count(CASE WHEN abs(m.{cite(m)} - f.s{details.index(d)}) > {TOLERANCE} "
                "THEN 1 END)"
                for m, d in paires
            )
            compares, *differents = _lire(
                adapter,
                f"SELECT count(*), {ecarts} FROM {cite(mere.nom)} m JOIN (SELECT "
                f"{cite(lien.colonne)} AS k, {sommes} FROM {cite(fille.nom)} GROUP BY 1) f "
                f"ON f.k = m.{cite(lien.vers_colonne)}",
            )[0]
            totaux += [
                Total(mere.nom, m, fille.nom, d, n, compares)
                for (m, d), n in zip(paires, differents, strict=True)
                if compares >= 5 and (n == 0 or m == d)
            ]
    return totaux


def profiler(adapter: DatabaseAdapter) -> Profil:
    infos = adapter.schema().tables
    tables = []
    for info in infos:
        lignes, colonnes = _profiler_colonnes(adapter, info)
        tables.append(Table(info.name, lignes, list(info.primary_key), colonnes))
    _lier(adapter, infos, tables)
    for table in tables:
        _croiser_les_codes(adapter, table)
        _taxes(adapter, table)
        if 0 < table.lignes <= MAX_DISTINCT_VALUES and len(tables) > 1:
            visibles = ", ".join(cite(c.nom) for c in table.colonnes if not c.personnelle)
            if "," in visibles:
                table.contenu = _lire(adapter, f"SELECT {visibles} FROM {cite(table.nom)}")
    return Profil(tables, _totaux(adapter, tables))


def codes_visibles(c: ColumnInfo) -> list[str]:
    """Les codes (`ANN`, `T2`) qu'un dictionnaire devrait expliquer."""
    if not c.values or est_personnelle(c.name, c.values):
        return []
    return [v for v in c.values if re.fullmatch(r"[A-Z]{1,6}\d?", v)]

"""Les noms cités dans la question, retrouvés dans la source AVANT d'écrire le SQL.

Le défaut : « quel chiffre d'affaires avec Ciclables du Ponant ? » recevait le total de tous
les clients, et « combien Grand Braquet nous a-t-il rapporté ? » celui d'un produit au nom
voisin. Le schéma montré au modèle ne liste pas une colonne de plus de quinze valeurs : il ne
sait ni où chercher un nom, ni s'il existe.

Deux temps, sans appel au modèle :

- ``relier`` cherche chaque nom dans les colonnes de libellés, accents, casse et petites fautes
  ignorés. Le modèle reçoit la colonne, la valeur exacte et les identifiants de la ligne, ou
  l'information que le nom n'existe pas. **Seule la valeur trouvée est montrée, jamais la
  liste** : une colonne de libellés peut porter des noms de personnes.
- ``Liens.defaut`` vérifie que la requête qui calcule le chiffre porte sur ce nom.

Un nom écrit sans majuscule et absent de la source n'est pas vu : rien ne le distingue d'un mot
ordinaire.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher, get_close_matches

import sqlglot
from sqlglot import exp

from data_analyst_agent.agents.retrieval.sql import DatabaseAdapter, QueryError, SchemaInfo

# Au-delà, une colonne n'est pas lue, et plus aucun nom n'est déclaré absent.
MAX_LIBELLES = 5_000
MAX_CANDIDATS = 3
_RESSEMBLANCE = 0.85
_COUVERTURE = 2 / 3

_LIAISONS = {"de", "du", "des", "d", "la", "le", "les", "l"}
# Ne distinguent pas un nom d'un autre : « Grand Braquet » est « Grand Braquet SA ».
_VIDES = _LIAISONS | {"sa", "sas", "sarl", "eurl", "fr", "com", "mr", "mrs", "miss", "n", "no"}
# Des majuscules qui ne nomment rien dans les données.
_COURANTS = {
    *("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre"),
    *("octobre", "novembre", "decembre", "lundi", "mardi", "mercredi", "jeudi", "vendredi"),
    *("samedi", "dimanche", "noel", "paques", "france", "europe", "excel", "python"),
    *("postgres", "duckdb", "bonjour", "merci", "monsieur", "madame"),
}


def _plat(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", texte.lower())
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _mots(texte: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _plat(texte))


def _utiles(texte: str) -> list[str]:
    return [m for m in _mots(texte) if m not in _VIDES]


def _proches(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < 4 or any(c.isdigit() for c in a + b):
        return False
    return SequenceMatcher(None, a, b).ratio() >= _RESSEMBLANCE


def _est_un_code(valeur: str) -> bool:
    """``CLI-15``, ``110152``, ``BASE`` : un numéro ou des capitales, sans espace. Pas un nom."""
    return not re.search(r"\s", valeur) and (valeur.isupper() or any(map(str.isdigit, valeur)))


@dataclass(frozen=True)
class Candidat:
    """Une valeur de la source qui peut être le nom cité."""

    table: str
    colonne: str
    valeur: str
    # Les identifiants de la ligne. Vide quand le libellé se répète dans la table.
    identifiants: tuple[tuple[str, object], ...] = ()
    # Les colonnes, de cette table et des autres, où l'un de ces identifiants peut se filtrer.
    cles: tuple[tuple[str, object], ...] = ()

    def en_clair(self) -> str:
        texte = f"`{self.table}.{self.colonne}` = {_litteral(self.valeur)}"
        if self.identifiants:
            texte += f" ({', '.join(f'{c} = {_litteral(v)}' for c, v in self.identifiants)})"
        return texte


def _litteral(valeur: object) -> str:
    return "'" + valeur.replace("'", "''") + "'" if isinstance(valeur, str) else str(valeur)


@dataclass(frozen=True)
class Nom:
    """Un nom de la question. Sans candidat, il est introuvable dans la source."""

    texte: str
    candidats: tuple[Candidat, ...] = ()
    exact: bool = False
    # Une ville, un type : la valeur se répète, elle précise un autre nom plus qu'elle ne désigne.
    precise: bool = False
    # Sans majuscule, un mot seul ou une valeur que le schéma montre déjà (« 1re classe ») peut
    # se dire autrement dans le SQL : on informe, on ne contrôle pas.
    controle: bool = True

    def pour_le_modele(self) -> str:
        if not self.candidats:
            return (
                f"- « {self.texte} » : INTROUVABLE, aucun nom de cette source ne lui "
                "correspond. Ne devine pas de code, ne prends pas un nom voisin, et ne donne pas "
                "un total général à sa place : réponds que ce nom est introuvable, sans chiffre."
            )
        ou = " ou ".join(c.en_clair() for c in self.candidats)
        if self.exact and len(self.candidats) == 1:
            return f"- « {self.texte} » : {ou}"
        if len(self.candidats) == 1:
            return f"- « {self.texte} » : {ou}, nom proche ; cite ce nom exact dans ta réponse."
        return f"- « {self.texte} » : {ou} ; choisis d'après la question."


@dataclass(frozen=True)
class DefautDeNom:
    """Une requête qui calcule sans porter sur un nom que la question cite."""

    nom: Nom

    def pour_le_modele(self) -> str:
        if not self.nom.candidats:
            return (
                f"« {self.nom.texte} » est introuvable dans cette source, et ta requête calcule "
                "un chiffre qui ne porte pas sur lui. Réponds que ce nom est introuvable, sans "
                "donner de chiffre."
            )
        ou = " ou ".join(c.en_clair() for c in self.nom.candidats)
        return (
            f"La question porte sur « {self.nom.texte} », et ta dernière requête ne filtre pas "
            f"dessus. Dans la source : {ou}. Rappelle run_sql avec ce filtre, puis réponds."
        )

    def pour_l_utilisateur(self) -> str:
        if not self.nom.candidats:
            return (
                f"Avertissement sur ce calcul : « {self.nom.texte} » est introuvable dans cette "
                "source. Le résultat ne porte pas sur ce nom."
            )
        return (
            f"Avertissement sur ce calcul : la requête ne filtre pas sur « {self.nom.texte} ». "
            "Le résultat peut porter sur autre chose que ce qui est demandé."
        )


@dataclass(frozen=True)
class Liens:
    noms: tuple[Nom, ...] = field(default=())

    def pour_le_modele(self) -> str:
        if not self.noms:
            return ""
        lignes = "\n".join(nom.pour_le_modele() for nom in self.noms)
        return f"\n\nNoms de la question, cherchés dans la source :\n{lignes}"

    def defaut(self, sql: str, lignes: Sequence[Sequence[object]]) -> DefautDeNom | None:
        """Le premier nom que cette requête de calcul ignore, sinon ``None``.

        Une requête sans agrégat ne calcule rien : elle n'est pas jugée. Un nom que le résultat
        affiche n'est pas ignoré non plus, un classement par client le porte sans le filtrer.
        """
        if not any(nom.controle for nom in self.noms):
            return None
        try:
            arbre = sqlglot.parse_one(sql)
        except sqlglot.errors.SqlglotError:
            return None
        if not arbre.find(exp.AggFunc):
            return None
        filtres = list(_filtres(arbre))
        affiches = {_plat(v) for ligne in lignes for v in ligne if isinstance(v, str)}
        ignores = [
            nom
            for nom in self.noms
            if not any(_porte_sur(nom, *f) for f in filtres)
            and not any(_plat(c.valeur) in affiches for c in nom.candidats)
        ]
        # « Le Dérailleur, à Grenoble » : filtrer sur le client suffit.
        un_seul_suffit = any(n not in ignores and n.candidats and not n.precise for n in self.noms)
        for nom in ignores:
            if nom.controle and not (nom.precise and un_seul_suffit):
                return DefautDeNom(nom)
        return None


def _filtres(arbre: exp.Expression) -> Iterator[tuple[str, str]]:
    """Chaque (colonne, littéral) comparé par ``=``, ``IN`` ou ``LIKE``, négations exclues."""
    for noeud in arbre.find_all(exp.EQ, exp.In, exp.Like, exp.ILike):
        if noeud.find_ancestor(exp.Not):
            continue
        colonne = noeud.find(exp.Column)
        if colonne is None:
            continue
        valeurs = noeud.expressions if isinstance(noeud, exp.In) else [noeud]
        for valeur in valeurs:
            for litteral in valeur.find_all(exp.Literal):
                yield colonne.name.lower(), litteral.this


def _porte_sur(nom: Nom, colonne: str, valeur: str) -> bool:
    mots = _utiles(valeur)
    if not nom.candidats:
        # Chercher un nom absent est légitime : le vide ou le zéro obtenu répond.
        return any(_proches(a, b) for a in mots for b in _utiles(nom.texte))
    for candidat in nom.candidats:
        if colonne == candidat.colonne.lower():
            # ``LIKE '%Braquet%'`` suffit, ``LIKE '%'`` non.
            cherche = "".join(mots)
            if cherche and cherche in "".join(_utiles(candidat.valeur)):
                return True
        if any(colonne == c.lower() and valeur == str(v) for c, v in candidat.cles):
            return True
    return False


# --- la recherche ----------------------------------------------------------------


@dataclass(frozen=True)
class _Libelle:
    table: str
    colonne: str
    valeur: str
    mots: tuple[str, ...]
    unique: bool  # le libellé désigne UNE ligne de sa table
    montre: bool  # le schéma donné au modèle liste déjà cette valeur


def relier(
    question: str, schema: SchemaInfo, adapter: DatabaseAdapter, dictionnaire: str = ""
) -> Liens:
    """Les noms que la question cite, avec ce que la source en sait."""
    libelles, vocabulaire, complet = _lire_les_libelles(schema, adapter)
    mots = [
        (m.group(), m.start(), m.end())
        for m in re.finditer(r"[^\W_]+", unicodedata.normalize("NFC", question))
    ]
    groupes = _groupes_a_majuscule(question, mots)
    connus = vocabulaire | set(_mots(f"{schema.to_prompt()} {dictionnaire}")) | _COURANTS
    trouves = _trouver(mots, groupes, libelles)
    absents = []
    for debut, fin in groupes if complet else []:
        dedans = [t for t in trouves if t[0] <= fin and debut <= t[1]]
        pris = {i for d, f, _, _ in dedans for i in range(d, f + 1)}
        reste = " ".join(mots[i][0] for i in range(debut, fin + 1) if i not in pris)
        if all(_est_connu(m, connus) for m in _utiles(reste)):
            continue
        # « Bike Center Paris » : trouver la ville n'est pas trouver le client.
        trouves = [t for t in trouves if t not in dedans]
        absents.append(Nom(texte=question[mots[debut][1] : mots[fin][2]]))
    noms = [
        Nom(
            texte=question[mots[debut][1] : mots[fin][2]],
            candidats=tuple(_candidat(li, schema, adapter) for li in choisis[:MAX_CANDIDATS]),
            exact=exact,
            precise=not any(li.unique for li in choisis),
            controle=len(choisis) <= MAX_CANDIDATS
            and (
                any(m[0][0].isupper() for m in mots[debut : fin + 1])
                or (fin > debut and not any(li.montre for li in choisis))
            ),
        )
        for debut, fin, exact, choisis in trouves
    ]
    return Liens((*noms, *absents))


def _est_connu(mot: str, connus: set[str]) -> bool:
    return len(mot) < 3 or mot in connus or bool(get_close_matches(mot, connus, 1, _RESSEMBLANCE))


def _lire_les_libelles(
    schema: SchemaInfo, adapter: DatabaseAdapter
) -> tuple[list[_Libelle], set[str], bool]:
    """Les libellés de la source, tous ses mots, et « tout a-t-il été lu ? »."""
    libelles: list[_Libelle] = []
    vocabulaire: set[str] = set()
    complet = True
    for table in schema.tables:
        for colonne in table.columns:
            if not any(t in colonne.type.upper() for t in ("CHAR", "TEXT", "STRING")):
                continue
            try:
                lignes = adapter.run(
                    f'SELECT "{colonne.name}", count(*) FROM "{table.name}" '
                    f'WHERE "{colonne.name}" IS NOT NULL GROUP BY 1 LIMIT {MAX_LIBELLES + 1}',
                    max_rows=MAX_LIBELLES + 1,
                ).rows
            except QueryError:
                complet = False
                continue
            if len(lignes) > MAX_LIBELLES:
                complet = False
                continue
            unique = all(n == 1 for _, n in lignes)
            valeurs = [str(v) for v, _ in lignes]
            for valeur in valeurs:
                vocabulaire.update(_mots(valeur))
            # Une catégorie (« magasin », « T2 ») : le schéma en montre déjà les valeurs.
            if colonne.values and not unique:
                continue
            libelles += [
                _Libelle(table.name, colonne.name, valeur, utiles, unique, bool(colonne.values))
                for valeur in valeurs
                if not _est_un_code(valeur)
                and (utiles := tuple(_utiles(valeur)))
                and max(map(len, utiles)) >= 3
            ]
    return libelles, vocabulaire, complet


def _groupes_a_majuscule(question: str, mots: list[tuple[str, int, int]]) -> list[tuple[int, int]]:
    """Les suites de mots à majuscule : « Vélos du Soleil », « Biarritz — Plage ».

    Le premier mot d'une phrase ne compte pas : sa majuscule ne dit rien. Un sigle (« CA »,
    « TTC ») ou un code (« M-006 ») non plus. Une question tout en capitales ne dit rien.
    """
    if not any(c.islower() for c in question):
        return []

    def majuscule(i: int) -> bool:
        mot, debut, _ = mots[i]
        avant = question[:debut].rstrip(" \n\t«\"'“*-—")
        if not avant or avant[-1] in ".?!:\n":
            return False
        return mot[0].isupper() and any(c.islower() for c in mot) and not any(map(str.isdigit, mot))

    def colle(i: int) -> bool:
        return (
            re.fullmatch(r"[\s'\u2019\u2013\u2014-]*", question[mots[i][2] : mots[i + 1][1]])
            is not None
        )

    groupes = []
    i = 0
    while i < len(mots):
        if not majuscule(i):
            i += 1
            continue
        fin = j = i
        while j + 1 < len(mots) and colle(j):
            j += 1
            if majuscule(j):
                fin = j
            elif _plat(mots[j][0]) not in _LIAISONS:
                break
        groupes.append((i, fin))
        i = fin + 1
    return groupes


def _trouver(
    mots: list[tuple[str, int, int]], groupes: list[tuple[int, int]], libelles: list[_Libelle]
) -> list[tuple[int, int, bool, list[_Libelle]]]:
    """(début, fin, exact, libellés) de chaque nom retrouvé, sans recouvrement.

    Le nom complet l'emporte sur le nom partiel, puis le plus long : « Roue Libre Rennes » avant
    la ville de Rennes.
    """
    plats = [_plat(m[0]) for m in mots]
    utiles = [i for i, m in enumerate(plats) if m not in _VIDES]
    # Un mot « distinctif » n'est que dans un libellé de sa colonne : « Rade », pas « vélo ».
    du_vocabulaire = {mot for li in libelles for mot in li.mots}
    voisins = [{m for m in du_vocabulaire if _proches(p, m)} for p in plats]
    frequences = Counter((li.table, li.colonne, mot) for li in libelles for mot in set(li.mots))
    passages: dict[tuple[int, int], list[tuple[bool, int, bool, _Libelle]]] = {}
    for libelle in libelles:
        attendus = libelle.mots
        for rang, depart in enumerate(utiles):
            if voisins[depart].isdisjoint(attendus):
                continue
            restants = list(attendus)
            pris: list[int] = []
            for i in utiles[rang : rang + len(attendus)]:
                mot = next((a for a in restants if a in voisins[i]), None)
                if mot is None:
                    break
                restants.remove(mot)
                pris.append(i)
            complet = not restants
            couverts = set(attendus) - set(restants)
            distinctif = any(
                frequences[libelle.table, libelle.colonne, m] == 1 for m in couverts if len(m) > 3
            )
            groupe = any(d <= pris[0] and f <= pris[-1] and f >= pris[0] for d, f in groupes)
            if len(attendus) == 1 and plats[depart] != attendus[0] and not groupe:
                continue  # « tous » n'est pas la ville de Tours
            assez = len(pris) / len(attendus) >= _COUVERTURE or groupe
            if complet or (distinctif and assez):
                exact = complet and [plats[i] for i in pris] == list(attendus)
                passages.setdefault((pris[0], pris[-1]), []).append(
                    (complet, len(pris), exact, libelle)
                )
    classes = sorted(
        ((max((c, n) for c, n, _, _ in lot), bornes, lot) for bornes, lot in passages.items()),
        key=lambda x: (x[0][0], x[0][1]),
        reverse=True,
    )
    retenus: list[tuple[int, int, bool, list[_Libelle]]] = []
    for (complet, _), (debut, fin), lot in classes:
        if any(debut <= f and d <= fin for d, f, _, _ in retenus):
            continue
        bons = [(e, li) for c, _, e, li in lot if c == complet]
        exacts = [li for e, li in bons if e]
        retenus.append((debut, fin, bool(exacts), exacts or [li for _, li in bons]))
    return sorted(retenus, key=lambda r: r[0])


def _candidat(libelle: _Libelle, schema: SchemaInfo, adapter: DatabaseAdapter) -> Candidat:
    simple = Candidat(libelle.table, libelle.colonne, libelle.valeur)
    if not libelle.unique:
        return simple
    table = next(t for t in schema.tables if t.name == libelle.table)
    try:
        lu = adapter.run(
            f'SELECT * FROM "{libelle.table}" '
            f'WHERE "{libelle.colonne}" = {_litteral(libelle.valeur)}',
            max_rows=1,
        )
    except QueryError:
        return simple
    if not lu.rows:
        return simple
    ligne = dict(zip(lu.columns, lu.rows[0], strict=True))
    cles = _colonnes_uniques(table.name, ligne, adapter)
    identifiants = tuple(
        (c, v)
        for c, v in cles
        if c in table.primary_key or (isinstance(v, str) and c.lower().startswith("code"))
    )
    for autre in schema.tables:
        for lien in autre.foreign_keys:
            if lien.ref_table == table.name and lien.ref_column in ligne:
                cles.append((lien.column, ligne[lien.ref_column]))
    return Candidat(libelle.table, libelle.colonne, libelle.valeur, identifiants, tuple(cles))


def _colonnes_uniques(
    table: str, ligne: dict[str, object], adapter: DatabaseAdapter
) -> list[tuple[str, object]]:
    """Les colonnes dont la valeur désigne cette ligne à elle seule, déclarées clés ou non."""
    comptes = ", ".join(f'count(DISTINCT "{c}")' for c in ligne)
    try:
        total, *distincts = adapter.run(f'SELECT count(*), {comptes} FROM "{table}"').rows[0]
    except QueryError:
        return []
    return [(c, v) for (c, v), n in zip(ligne.items(), distincts, strict=True) if n == total]

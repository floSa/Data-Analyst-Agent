"""Propose le dictionnaire d'une source : ce que la base prouve, et ce qu'il faut demander.

Écrit deux fichiers à côté des dictionnaires du catalogue, sans jamais en écraser un :

- ``<source>.brouillon.md`` : le dictionnaire, règles de calcul en tête, puis une ligne par table
  et par colonne. Une phrase sans mention est lue dans la base ; une supposition porte
  « À CONFIRMER » ;
- ``<source>.questions.md`` : les questions à poser à une personne qui connaît la base.

Le profil est du code (``profil_source.py``). Le modèle local ne propose que le sens des tables, des
colonnes et des codes, toujours « À CONFIRMER » ; ``--sans-modele`` s'en passe.

    uv run python scripts/brouillon_dictionnaire.py sources/metier/catalogue.yaml ventes
"""

from __future__ import annotations

import argparse
import re
import sys
from contextlib import closing
from pathlib import Path

from profil_source import CLE, Colonne, Profil, Table, a_plat, profiler
from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models import Model

from data_analyst_agent.agents.dictionnaire import preparer
from data_analyst_agent.agents.retrieval.catalog import Source, load_catalog, open_source
from data_analyst_agent.config import get_settings
from data_analyst_agent.llm import build_model

DOUTE = "À CONFIRMER"
QUESTIONS_MAX = 12
ETAT = re.compile(r"(^|_)(statut|status|etat|state)(_|$)")
ARGENT = re.compile(r"(^|_)(montant|prix|total|ca|amount|price|cout|cost|tarif)(_|$)")
TAXE = re.compile(r"(^|_)(ht|ttc|tva|net|brut)(_|$)")
CODE = re.compile(r"[A-Z]{1,6}\d?|\d{1,2}")
ANNULE = re.compile(r"\b(ann(ul\w*)?|cancel\w*|void\w*|rejet\w*|refus\w*)\b", re.I)

CONSIGNE = """
Tu aides à documenter une base de données, en français. On te donne une table et ce qu'on a mesuré
dans ses colonnes. Propose le sens le plus probable, en t'appuyant sur les noms et les valeurs.
- `ligne` : ce que représente UNE ligne de la table, en une courte phrase.
- `colonnes` : pour chaque colonne, son sens en douze mots au plus, avec l'unité si le nom la donne.
- `codes` : pour chaque colonne dont les valeurs sont des codes ou des abréviations, le sens de
  chaque code en quatre mots au plus. Rien pour les valeurs déjà en clair.
N'invente ni règle de calcul ni chiffre. Si tu ne sais pas, écris « inconnu ».
""".strip()


class Formulation(BaseModel):
    ligne: str = ""
    colonnes: dict[str, str] = Field(default_factory=dict)
    codes: dict[str, dict[str, str]] = Field(default_factory=dict)


def _propre(texte: str, taille: int) -> str:
    texte = " ".join(texte.replace("|", "/").split()).strip(" .")
    texte = re.sub(r"^une ligne (représente|décrit|correspond à) ", "", texte, flags=re.I)
    return "" if "inconnu" in texte.lower() or len(texte) > taille else texte


def formuler(profil: Profil, source: Source, modele: Model) -> dict[str, Formulation]:
    """Le sens proposé par le modèle, table par table. Ce qui n'est pas dans la base est jeté."""
    agent = Agent(modele, output_type=Formulation, system_prompt=CONSIGNE, retries=2)
    tables = ", ".join(t.nom for t in profil.tables)
    rendu = {}
    for t in profil.tables:
        lignes = "\n".join(f"- {c.nom} ({c.type}) : {_faits(t, c)}" for c in t.colonnes)
        demande = (
            f"Source `{source.name}` : {source.description}\nTables de la source : {tables}\n\n"
            f"Table `{t.nom}`, {t.lignes} lignes :\n{lignes}"
        )
        a_expliquer = [f"{c.nom} ({', '.join(_codes(t, c))})" for c in t.colonnes if _codes(t, c)]
        if a_expliquer:
            demande += f"\n\nCodes à expliquer dans `codes` : {' ; '.join(a_expliquer)}"
        try:
            f = agent.run_sync(demande).output
        except Exception as exc:  # le modèle est facultatif : le profil suffit au brouillon
            print(f"{t.nom} : pas de formulation ({type(exc).__name__})", file=sys.stderr)
            continue
        connues = {c.nom: {v for v, _ in c.frequentes} for c in t.colonnes}
        rendu[t.nom] = Formulation(
            ligne=_propre(f.ligne, 160),
            colonnes={c: _propre(s, 120) for c, s in f.colonnes.items() if c in connues},
            codes={
                c: {v: _propre(s, 50) for v, s in sens.items() if v in connues[c]}
                for c, sens in f.codes.items()
                if c in connues
            },
        )
    return rendu


def _codes(t: Table, c: Colonne) -> list[str]:
    """Les valeurs d'une colonne si ce sont des codes à expliquer, dans l'ordre."""
    valeurs = sorted(v for v, _ in c.frequentes)
    liee = c.nom in {x.colonne for x in t.liens} or c.formes or t.contenu
    # Quatre nombres ou plus : une quantité plutôt qu'un code.
    chiffres = c.genre == "nombre" and len(valeurs) > 3
    return [] if liee or chiffres or not all(map(CODE.fullmatch, valeurs)) else valeurs


def _nombre(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _faits(t: Table, c: Colonne) -> str:
    """Ce que la base prouve d'une colonne, en une ligne."""
    liens = [x for x in t.liens if x.colonne == c.nom]
    cle = [c.nom] == t.cle or (c.unique and not t.cle and CLE.search(a_plat(c.nom)))
    dits = []
    if cle:
        dits.append("identifie la ligne")
    for x in liens:
        preuve = "clé étrangère" if x.declare else "jointure vérifiée, non déclarée,"
        if x.orphelines:
            preuve = f"jointure probable ({x.orphelines} valeurs sans correspondance, {DOUTE})"
        dits.append(f"{preuve} vers `{x.vers}.{x.vers_colonne}`")
    if c.personnelle:
        dits.append("données personnelles possibles, valeurs non montrées")
    if c.vides:
        dits.append(f"{_nombre(c.vides)} vides")
    if c.distinctes == 0:
        dits.append("aucune valeur lue")
    elif c.formes:
        dits.append("format " + ", ".join(f"`{f}`" for f in c.formes))
    if c.frequentes and not cle and not liens and not c.formes and not t.contenu:
        dits.append("valeurs : " + ", ".join(f"`{v}` ({_nombre(n)})" for v, n in c.frequentes))
    elif c.mini is not None and not cle and not liens:
        bas, haut = (
            f"{v:g}" if isinstance(v, float | int) and abs(v) < 1e5 else str(v).split("T")[0]
            for v in (c.mini, c.maxi)
        )
        dits.append(f"de {bas} à {haut}" if bas != haut else f"toujours {bas}")
    elif c.genre == "texte" and not c.formes and not c.personnelle and not cle and not liens:
        dits.append(
            "voir le contenu" if t.contenu else f"{_nombre(c.distinctes)} valeurs différentes"
        )
    return ", ".join(dits)


def _regles(profil: Profil, sens: dict[str, Formulation]) -> tuple[list[str], list[str]]:
    """Les règles de calcul, défaut d'abord, et les questions qu'elles posent."""
    regles = [
        "**Règle par défaut : AUCUN filtre.** Un comptage, un classement ou une somme porte sur "
        "toutes les lignes, sauf dans les cas nommés ci-dessous."
    ]
    questions = []
    for t in profil.tables:
        for c in t.colonnes:
            nom = f"`{t.nom}.{c.nom}`"
            codes = sens.get(t.nom, Formulation()).codes.get(c.nom, {})
            annules = [v for v, _ in c.frequentes if ANNULE.search(f"{v} {codes.get(v, '')}")]
            if ETAT.search(a_plat(c.nom)) and c.frequentes:
                regle = f"**{nom}** : compter les lignes de `{t.nom}` ne demande aucun filtre."
                if annules:
                    liste = ", ".join(f"'{v}'" for v in annules)
                    regle += (
                        f" {DOUTE} : {liste} semble désigner des lignes annulées ; toute somme de "
                        f"montants ou de quantités les écarte (`{c.nom} NOT IN ({liste})`), aucun "
                        "comptage ne le fait."
                    )
                regles.append(regle)
                valeurs = ", ".join(f"`{v}`" for v, _ in c.frequentes)
                questions.append(
                    f"{nom} vaut {valeurs}. Que veut dire chaque valeur ? Lesquelles faut-il "
                    "écarter d'une somme (montants, quantités) ? D'un comptage ?"
                )
            for valeur, n in c.sentinelles:
                regle = f"**{nom} = {valeur}** ({_nombre(n)} lignes) : absence de valeur probable "
                regle += f"({DOUTE}). "
                if c.genre == "nombre":
                    regle += (
                        f"Moyenne, somme, minimum, maximum : `WHERE {c.nom} <> {valeur}`. Compter "
                        "les lignes ne demande aucun filtre."
                    )
                    if c.zeros:
                        regle += f" `0` ({_nombre(c.zeros)} lignes) est une vraie valeur ({DOUTE})."
                else:
                    regle += f"À traiter comme un vide, et à écarter d'un calcul sur `{c.nom}`."
                regles.append(regle)
                questions.append(
                    f"{nom} vaut {valeur} sur {_nombre(n)} lignes. Est-ce « non renseigné » ?"
                    + (" Et 0 est-il une vraie mesure ?" if c.zeros else "")
                )
        # Un seul code suffit à dire le signe : celui qui a le moins de valeurs.
        for mesure in dict.fromkeys(s[0] for s in t.signees):
            _, code, moins, plus = min(
                (s for s in t.signees if s[0] == mesure), key=lambda s: len(s[2] + s[3])
            )
            negatifs, positifs = (", ".join(f"'{v}'" for v in vs) for vs in (moins, plus))
            regles.append(
                f"**`{t.nom}.{mesure}` est signée** : négative pour `{code}` = {negatifs}, "
                f"positive pour {positifs}. Un volume se somme pour un seul côté, en valeur "
                f"absolue : `sum(abs({mesure})) ... WHERE {code} IN ({negatifs})`. "
                "Sommée sans filtre, elle donne la variation nette, et rien d'autre."
            )
        for mesure, code, valeur in t.nulles_pour:
            regles.append(
                f"**`{t.nom}.{mesure}` vaut toujours 0 quand `{code}` = '{valeur}'** : ces lignes "
                "ne changent pas une somme, mais elles abaissent une moyenne. Ne les écarter que "
                "si la question le demande."
            )
        for ht, ttc, rapport in t.taxes:
            preuve = (
                f"`{ttc}` = `{ht}` multiplié par {rapport:g}" if rapport else f"`{ht}` et `{ttc}`"
            )
            regles.append(
                f"**`{t.nom}`** : {preuve}. C'est le même montant, hors taxes et toutes taxes "
                f"comprises : ne jamais les additionner. Sans précision, `{ht}` ({DOUTE})."
            )
            questions.append(
                f"Un « chiffre d'affaires » se lit-il sur `{t.nom}.{ht}` ou `{t.nom}.{ttc}` ?"
            )
    for x in profil.totaux:
        if x.differents == 0:
            regles.append(
                f"**`{x.mere}.{x.mesure}` est le total de la table `{x.mere}`** : il égale la "
                f"somme des `{x.fille}.{x.detail}`. Une fois `{x.fille}` jointe, il est répété à "
                f"chaque ligne : sommer alors `{x.detail}`, jamais `{x.mesure}`."
            )
        else:
            regles.append(
                f"**`{x.mere}.{x.mesure}` n'égale pas la somme des `{x.fille}.{x.detail}`** "
                f"({_nombre(x.differents)} cas sur {_nombre(x.compares)}). Pour un total, prendre "
                f"`{x.mere}` ({DOUTE}) ; `{x.fille}` sert à répartir."
            )
            questions.append(
                f"`{x.mere}.{x.mesure}` et la somme de `{x.fille}.{x.detail}` diffèrent. Lequel "
                "fait foi pour un total ?"
            )
    totalises = {(x.mere, x.fille) for x in profil.totaux if x.differents == 0}
    meres = [
        (x.vers, t.nom)
        for t in profil.tables
        for x in t.liens
        if (x.vers, t.nom) not in totalises
        and any(m.mesures() and not m.contenu for m in profil.tables if m.nom == x.vers)
    ]
    if meres:
        paires = ", ".join(f"`{m}` vers `{f}`" for m, f in meres)
        regles.append(
            f"**Joindre {paires} répète chaque ligne de la première table** : ne pas sommer ses "
            "colonnes après cette jointure."
        )
    for nom, tables in profil.homonymes().items():
        if ETAT.search(a_plat(nom)) or any(
            t.colonne(nom).genre == "nombre" for t in profil.tables if t.nom in tables
        ):
            regles.append(
                f"**`{nom}` existe dans {', '.join(f'`{t}`' for t in tables)}** : "
                "préciser la table."
            )
    flous = [
        f"`{t.nom}.{c.nom}`"
        for t in profil.tables
        for c in t.colonnes
        if c.genre == "nombre"
        and ARGENT.search(a_plat(c.nom))
        and not CLE.search(a_plat(c.nom))
        and not TAXE.search(a_plat(c.nom))
    ]
    if flous:
        questions.append(f"Hors taxes ou toutes taxes : {', '.join(flous)} ?")
    return regles, questions


def rediger(profil: Profil, source: Source, sens: dict[str, Formulation]) -> tuple[str, str]:
    """Le brouillon de dictionnaire, et la liste de questions qui va avec."""
    regles, questions = _regles(profil, sens)
    morceaux = [
        f"# Dictionnaire — `{source.name}` (brouillon à relire)",
        f"Sans mention : lu dans la base. « {DOUTE} » : supposition, à vérifier.",
        "## Règles de calcul",
        "\n".join(f"- {r}" for r in regles),
    ]
    for t in profil.tables:
        dit = sens.get(t.nom, Formulation())
        ligne = f"Une ligne : {dit.ligne} ({DOUTE})." if dit.ligne else ""
        rangees = ["| Colonne | Sens et contenu |", "|---|---|"]
        for c in t.colonnes:
            # Une clé ou une jointure prouvée se passe d'une paraphrase.
            sure = c.nom in t.cle or c.nom in {x.colonne for x in t.liens}
            propose = "" if sure else dit.colonnes.get(c.nom, "")
            parties = [f"{propose} ({DOUTE})" if propose else "", _faits(t, c)]
            codes = [f"`{v}` = {s}" for v, s in dit.codes.get(c.nom, {}).items() if s]
            parties.append(f"sens {DOUTE} : {', '.join(codes)}" if codes else "")
            rangees.append(f"| `{c.nom}` | {' ; '.join(p for p in parties if p) or c.type} |")
        morceaux += [f"## `{t.nom}` — {_nombre(t.lignes)} lignes", ligne, "\n".join(rangees)]
        if t.contenu:
            visibles = [c for c in t.colonnes if not c.personnelle]
            entete = " / ".join(f"`{c.nom}`" for c in visibles)
            lignes = "\n".join("- " + " / ".join(str(v) for v in r) for r in t.contenu)
            morceaux.append(f"Contenu entier ({entete}) :\n\n{lignes}")
    codes = [
        f"`{t.nom}.{c.nom}` ({', '.join(_codes(t, c))})"
        for t in profil.tables
        for c in t.colonnes
        if _codes(t, c) and not ETAT.search(a_plat(c.nom))
    ]
    if codes:
        questions.append(f"Que veut dire chaque code : {', '.join(codes)} ?")
    dates = [f"`{t.nom}.{c.nom}`" for t in profil.tables for c in t.colonnes if c.genre == "date"]
    if len(dates) > 1 and not source.date_reference:
        questions.append(
            f"Quelle date fixe la période : {', '.join(dates)} ? (`date_reference` du catalogue)"
        )
    muettes = [f"`{t.nom}`" for t in profil.tables if not sens.get(t.nom, Formulation()).ligne]
    if muettes:
        questions.append(f"Que représente une ligne de {', '.join(muettes)} ?")
    reste = questions[QUESTIONS_MAX:]
    liste = [f"{i}. {q}" for i, q in enumerate(questions[:QUESTIONS_MAX], 1)]
    if reste:
        liste.append(f"\n{len(reste)} autre(s) point(s) : chercher « {DOUTE} » dans le brouillon.")
    texte_questions = (
        f"# Questions sur `{source.name}`\n\nÀ poser à une personne qui connaît la base. Reporter "
        f"chaque réponse dans le brouillon, à la place de « {DOUTE} ».\n\n"
        + "\n".join(liste)
        + "\n\nPuis relire le sens proposé pour chaque table et chaque colonne.\n"
    )
    return "\n\n".join(m for m in morceaux if m) + "\n", texte_questions


def main() -> int:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("catalogue", type=Path)
    parseur.add_argument("source")
    parseur.add_argument(
        "--sortie", type=Path, help="dossier (défaut : dictionnaires/ du catalogue)"
    )
    parseur.add_argument("--sans-modele", action="store_true")
    args = parseur.parse_args()
    source = load_catalog(args.catalogue).get(args.source)
    dossier = args.sortie or args.catalogue.parent / "dictionnaires"
    cibles = [dossier / f"{source.name}.{suite}.md" for suite in ("brouillon", "questions")]
    for cible in cibles:
        if cible.exists():
            print(f"{cible} existe déjà : rien n'est écrit. Le déplacer d'abord.", file=sys.stderr)
            return 1
    reglages = get_settings()
    with closing(open_source(source)) as adapter:
        profil = profiler(adapter)
    sens = {} if args.sans_modele else formuler(profil, source, build_model(reglages))
    dossier.mkdir(parents=True, exist_ok=True)
    textes = rediger(profil, source, sens)
    for cible, texte in zip(cibles, textes, strict=True):
        with cible.open("x", encoding="utf-8") as fichier:
            fichier.write(texte)
        print(cible)
    print(f"{len(textes[0])} caractères, {textes[0].count(DOUTE)} points « {DOUTE} »")
    coupe = preparer(textes[0], reglages.dictionary_max_chars)
    if coupe.avis:
        print(coupe.avis)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

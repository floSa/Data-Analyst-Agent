"""Capacité ① — agent text-to-SQL à tools, self-correction sur erreur SQL.

Le modèle dispose de trois tools typés (list_tables, get_schema, run_sql) ;
une erreur SQL lui est renvoyée en texte pour qu'il corrige sa requête —
le nombre total d'allers-retours est borné (retrieval_request_limit).

Le prompt système porte aussi le DICTIONNAIRE de la source quand elle en déclare
un : le schéma dit les types, le dictionnaire dit ce que les valeurs veulent
dire, et c'est au moment d'écrire le WHERE qu'on en a besoin
(cf. `agents/dictionnaire`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import sqlglot
from pydantic import BaseModel
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits
from sqlglot import exp

from data_analyst_agent import prompts
from data_analyst_agent.agents.analysis.consigne import FiltreMonte
from data_analyst_agent.agents.dictionnaire import (
    EN_TETE_SQL,
    DictionnaireInjecte,
    bloc_de_prompt,
    preparer,
)
from data_analyst_agent.agents.retrieval.classement import grandeurs_non_projetees
from data_analyst_agent.agents.retrieval.diagnostic import (
    DEJA_ECHOUEE,
    DEJA_REUSSIE,
    aide_sur_les_durees,
    colonnes_exposees,
    porte_sur_une_colonne,
    pour_le_modele,
    signature,
)
from data_analyst_agent.agents.retrieval.etapes import (
    REPONSE_INCOMPLETE,
    Etape,
    avec_les_etapes,
    ce_qui_manque,
    garder,
)
from data_analyst_agent.agents.retrieval.etapes import consigne as consigne_des_etapes
from data_analyst_agent.agents.retrieval.noms import Liens, relier
from data_analyst_agent.agents.retrieval.objets import objet_repete
from data_analyst_agent.agents.retrieval.periodes import periode_non_couverte
from data_analyst_agent.agents.retrieval.renommage import grandeur_renommee
from data_analyst_agent.agents.retrieval.sql import (
    DatabaseAdapter,
    QueryError,
    QueryResult,
    SchemaInfo,
)
from data_analyst_agent.agents.retrieval.verification import (
    Sonde,
    colonnes_par_table,
    somme_multipliee,
    somme_sql_sans_son_filtre,
    sonde_de_l_adaptateur,
)
from data_analyst_agent.config import Settings, get_settings
from data_analyst_agent.llm import build_model

# Ce qu'on renvoie au modèle quand sa requête ordonne le résultat sur une
# grandeur que le SELECT ne rend pas (cf. `agents/retrieval/classement`).
#
# Appendu au résultat, jamais à sa place : le tableau est déjà calculé, il est
# juste, et le retenir pour forcer une correction transformerait un palmarès
# sans ses chiffres en tour mort. Le modèle reste libre de répondre avec ce
# qu'il a — c'est exactement le comportement d'avant ce correctif.
#
# **Sans porte de sortie, et c'est mesuré.** Une première rédaction offrait au
# modèle de garder son résultat « si le tri ne sert qu'à rendre la sortie
# lisible » : il a pris cette sortie 3 fois sur 3 sur la question qui a motivé
# tout ceci, et la relance ne réparait rien. Une consigne qui propose de ne
# rien faire se fait suivre à la lettre. Le coût de l'avoir retirée est qu'un
# tri purement cosmétique paiera un aller-retour — borné à UN par récupération,
# et mesuré à côté sur les 48 questions du parcours.
RELANCE_DE_CLASSEMENT = (
    "REMARQUE — ta requête ordonne le résultat sur {grandeurs}, que le SELECT ne "
    "rend pas. Le tableau ci-dessus montre l'ordre sans montrer ce qui le décide : "
    "il ne dit pas de combien le premier devance le second, et ne se vérifie pas. "
    "Ajoute {grandeurs} au SELECT, en gardant les colonnes déjà présentes, et "
    "rappelle run_sql avant de répondre."
)


# Ce qu'on rend quand le budget d'allers-retours s'épuise APRÈS au moins une
# requête réussie.
#
# **Le défaut : un résultat réussi, jeté** (C64). Mesuré 3 fois sur 3 sur « au
# total, combien d'unités sont sorties de l'atelier et combien sont parties en
# commande ? » : une requête aboutit, reçoit les deux remarques, et les essais
# suivants échouent tous sur une erreur de binder jusqu'à `request_limit`.
# L'exception remontait, le nœud de récupération la changeait en incident, et
# l'utilisateur lisait « la source de données n'a pas pu être interrogée » alors
# qu'un tableau attendait. C61 a posé la règle — jamais en silence, jamais jeté
# — et c'était le seul endroit du chemin SQL où l'on jetait.
#
# On sert donc la DERNIÈRE requête réussie, avec ce qu'elle a de suspect
# (`deps.avertissement`, réécrit à chaque réussite) et avec le fait qu'elle
# n'est pas une réponse aboutie : le modèle cherchait encore quand le budget
# s'est épuisé. Sans une seule requête réussie, il n'y a rien à servir et
# l'exception repart telle quelle : c'est bien un incident.
RESUME_DE_LA_LIMITE = (
    "Le nombre d'allers-retours autorisés a été atteint avant que la requête soit "
    "aboutie. Voici le dernier résultat obtenu."
)
AVERTISSEMENT_DE_LA_LIMITE = (
    "Avertissement sur ce calcul : le nombre d'allers-retours autorisés a été atteint "
    "avant qu'une requête corrigée aboutisse. Ce résultat est le dernier qui ait été "
    "obtenu, et il n'a pas été confirmé."
)


# Ce qu'on rend au modèle qui RÉPOND alors que sa dernière requête est fautive.
#
# Mesuré sur « quel produit s'est le plus vendu ? » : la remarque arrivait sous le tableau, et le
# modèle répondait aussitôt 298 en affirmant « annulées exclues », sept fois sur huit. Une remarque
# à côté d'un chiffre se lit comme une note ; une réponse refusée oblige à la traiter. Une fois
# seulement : s'il insiste, on sert avec l'avertissement, comme avant.
REPONSE_REFUSEE = (
    "Réponse refusée : elle s'appuie sur une requête dont le calcul est faux.\n{fautes}\n"
    "Appelle run_sql avec la requête corrigée, puis réponds avec le nouveau résultat."
)


class ExecutedQuery(BaseModel):
    sql: str
    ok: bool
    error: str | None = None


class RetrievalResult(BaseModel):
    """Issue d'une récupération : la donnée + la trace de ce qui a été exécuté."""

    summary: str
    sql: str | None = None
    result: QueryResult | None = None
    executed: list[ExecutedQuery] = []
    tools_used: list[str] = []  # vide = réponse non fondée sur la source
    # Ce qui manque encore à la requête qui SERT les chiffres — une somme
    # multipliée par une jointure, une somme sans le filtre que sa source
    # déclare ("" = rien à dire). La relance a été tentée et n'a pas corrigé :
    # on sert le tableau, et on dit ce qu'il a de suspect. Jamais en silence,
    # jamais jeté (cf. `agents/retrieval/verification`).
    avertissement: str = ""
    # Ce qui a été coupé du dictionnaire faute de budget ("" = rien). Remonte
    # jusqu'à la trace du tour, et de là jusqu'à l'utilisateur : le défaut
    # qu'on répare ici est un chiffre faux rendu en silence, on ne le remplace
    # pas par un dictionnaire amputé en silence.
    dictionary_notice: str = ""

    @property
    def grounded(self) -> bool:
        """La réponse s'appuie-t-elle sur au moins un regard sur la source ?"""
        return bool(self.tools_used)

    @property
    def succeeded(self) -> bool:
        return self.result is not None


@dataclass
class RetrievalDeps:
    adapter: DatabaseAdapter
    max_rows: int = 200
    question: str = ""
    # Le dictionnaire de la source, déjà taillé au budget. ``None`` = la source
    # n'en déclare pas, ou l'appelant n'en passe pas : le prompt est alors
    # exactement celui d'avant, ce qui est le comportement de `titanic` et
    # `iris` (aucune des deux ne déclare de dictionnaire).
    dictionnaire: DictionnaireInjecte | None = None
    # Les filtres que les sources montées déclarent sur leurs SOMMES
    # (``filtre_des_sommes``). Vide = aucune source du périmètre n'en déclare,
    # et la vérification du filtre ne dit alors jamais rien.
    filtres: list[FiltreMonte] = field(default_factory=list)
    executed: list[ExecutedQuery] = field(default_factory=list)
    last_success: tuple[str, QueryResult] | None = None
    # Outils réellement appelés. Un modèle peut répondre SANS en toucher aucun,
    # de mémoire, sur un jeu de données célèbre (« iris est un ensemble classique
    # de classification floristique… ») : c'est du savoir encyclopédique, pas une
    # lecture de la source, et sur des données privées ce serait de l'invention.
    tools_used: list[str] = field(default_factory=list)
    # Une relance de classement, et une seule, par récupération. Sans ce verrou,
    # un modèle qui passe outre se la verrait resservir à chaque requête
    # suivante, et la boucle mangerait `retrieval_request_limit` sur une
    # remarque qu'il a déjà lue.
    relance_de_classement: bool = False
    # Une relance par propriété du SQL, et une seule, pour la même raison. Deux
    # verrous et non un : une requête peut multiplier ET oublier son filtre, et
    # le modèle qui répare la jointure doit encore pouvoir s'entendre dire le
    # filtre. Deux allers-retours au pire, sous `retrieval_request_limit`.
    relance_de_multiplication: bool = False
    relance_de_filtre: bool = False
    relance_d_objet: bool = False
    relance_de_renommage: bool = False
    # Ce qui a déjà échoué dans ce tour : signature de la requête -> son erreur.
    # Sans lui, une requête renvoyée à l'identique recevait son erreur inchangée
    # et rien qui la distingue d'un premier essai — mesuré quatre fois de suite
    # sur la même chaîne, jusqu'à épuiser le budget (cf. `retrieval/diagnostic`).
    echecs: dict[str, str] = field(default_factory=dict)
    reussites: set[str] = field(default_factory=set)
    # Ce qui reste à dire de la DERNIÈRE requête réussie — celle qui sert les
    # chiffres. Réécrit à chaque requête réussie : une requête corrigée efface
    # l'avertissement de celle qu'elle remplace.
    avertissement: str = ""
    # Les calculs FAUX de la dernière requête réussie (somme multipliée, filtre déclaré oublié),
    # dits au modèle. Pas les autres remarques : un tri ou un nom de colonne se discute.
    fautes: list[str] = field(default_factory=list)
    reponse_refusee: bool = False
    # Les demandes enchaînées de la question (cf. `etapes`), et le résultat gardé de chacune.
    demandes: tuple[str, ...] = ()
    etapes: list[Etape] = field(default_factory=list)
    reponse_incomplete: bool = False
    allers_retours_max: int = 10
    # La sonde de cardinalité, construite au premier besoin : elle lit le
    # schéma, et une récupération qui n'écrit aucune somme n'a pas à le payer.
    _sonde: Sonde | None = None

    def sonde(self) -> Sonde:
        if self._sonde is None:
            self._sonde = sonde_de_l_adaptateur(self.adapter, self.adapter.schema())
        return self._sonde

    def tables_connues(self) -> dict[str, str]:
        return {t.name.lower(): t.name for t in self.adapter.schema().tables}


def build_retrieval_agent() -> Agent[RetrievalDeps, str]:
    agent: Agent[RetrievalDeps, str] = Agent(deps_type=RetrievalDeps, output_type=str)

    @agent.system_prompt
    def system_prompt(ctx: RunContext[RetrievalDeps]) -> str:
        return composer_le_prompt(ctx.deps.adapter.dialect, ctx.deps.dictionnaire)

    @agent.tool(sequential=True)  # une seule connexion : jamais deux à la fois
    def list_tables(ctx: RunContext[RetrievalDeps]) -> list[str]:
        """Liste les tables disponibles dans la source."""
        ctx.deps.tools_used.append("list_tables")
        return ctx.deps.adapter.schema().table_names()

    @agent.tool(sequential=True)  # une seule connexion : jamais deux à la fois
    def get_schema(ctx: RunContext[RetrievalDeps], table_name: str = "") -> str:
        """Schéma : tables, colonnes, types, clés étrangères.

        `table_name` : une table à décrire seule. Laisse vide — le défaut —
        pour le schéma COMPLET, qui est ce qu'il te faut dans presque tous les
        cas (une jointure se lit sur plusieurs tables à la fois).
        """
        ctx.deps.tools_used.append("get_schema")
        return _schema_lisible(ctx.deps.adapter.schema(), table_name)

    @agent.tool(sequential=True)  # une seule connexion : jamais deux à la fois
    def run_sql(ctx: RunContext[RetrievalDeps], query: str) -> str:
        """Exécute une requête SELECT et renvoie le résultat (ou l'erreur SQL)."""
        ctx.deps.tools_used.append("run_sql")
        query = avec_les_etapes(query, ctx.deps.etapes)
        try:
            result = ctx.deps.adapter.run(query, max_rows=ctx.deps.max_rows)
        except QueryError as exc:
            ctx.deps.executed.append(ExecutedQuery(sql=query, ok=False, error=str(exc)))
            return _retour_d_erreur(ctx.deps, query, str(exc))
        ctx.deps.executed.append(ExecutedQuery(sql=query, ok=True))
        ctx.deps.last_success = (query, result)
        rendu = result.to_markdown()
        remarques = _remarques(ctx.deps, query)
        cle = signature(query)
        if cle in ctx.deps.reussites and not ctx.deps.fautes:
            remarques.append(DEJA_REUSSIE)
        elif (
            ctx.deps.demandes
            and not ctx.deps.fautes
            and (etape := garder(query, result, ctx.deps.etapes))
        ):
            remarques.append(etape.pour_le_modele(ctx.deps.demandes))
        ctx.deps.reussites.add(cle)
        return f"{rendu}\n\n{chr(10).join(remarques)}" if remarques else rendu

    @agent.output_validator
    def refuser_un_calcul_faux(ctx: RunContext[RetrievalDeps], reponse: str) -> str:
        """Renvoie UNE fois la réponse fondée sur une requête qu'on sait fautive."""
        if ctx.deps.fautes and not ctx.deps.reponse_refusee:
            ctx.deps.reponse_refusee = True
            raise ModelRetry(REPONSE_REFUSEE.format(fautes="\n".join(ctx.deps.fautes)))
        return reponse

    @agent.output_validator
    def refuser_une_reponse_incomplete(ctx: RunContext[RetrievalDeps], reponse: str) -> str:
        """Renvoie UNE fois la réponse à deux demandes enchaînées dont une n'est pas calculée."""
        deps = ctx.deps
        # Il faut encore la place d'une requête, de sa correction et de la réponse.
        if deps.reponse_incomplete or ctx.usage.requests > deps.allers_retours_max - 3:
            return reponse
        if manque := ce_qui_manque(deps.demandes, deps.etapes, reponse):
            deps.reponse_incomplete = True
            raise ModelRetry(REPONSE_INCOMPLETE.format(manque=manque))
        return reponse

    return agent


def _retour_d_erreur(deps: RetrievalDeps, query: str, erreur: str) -> str:
    """L'erreur de la base, et les faits que la base n'a pas dits.

    Deux faits, l'un et l'autre vrais quelle que soit la question posée
    (cf. `agents/retrieval/diagnostic`) : cette requête exacte a-t-elle déjà
    échoué, et — si l'erreur porte sur une colonne — que chaque relation de la
    requête expose réellement. Ils s'ajoutent à l'erreur, jamais à sa place :
    c'est elle que le modèle doit lire d'abord.
    """
    faits: list[str] = []
    cle = signature(query)
    if cle in deps.echecs:
        faits.append(DEJA_ECHOUEE)
    deps.echecs[cle] = erreur
    if porte_sur_une_colonne(erreur):
        relations = colonnes_exposees(query, deps.adapter.schema())
        if relations:
            faits.append(pour_le_modele(relations))
    if aide := aide_sur_les_durees(erreur, deps.adapter.dialect, deps.question):
        faits.append(aide)
    return "\n".join([f"ERREUR SQL : {erreur}", *faits, "Corrige la requête et réessaie."])


def _remarques(deps: RetrievalDeps, query: str) -> list[str]:
    """Ce qu'on rend au modèle EN PLUS du tableau, et ce qu'on retient pour l'utilisateur.

    Trois propriétés du SQL, toutes vraies ou fausses quelle que soit la
    question : le palmarès qui porte ses chiffres (`classement`), la somme que
    la jointure ne doit pas multiplier et la somme que sa source oblige à
    filtrer (`verification`). Deux autres lisent aussi la question : les lignes comptées
    à la place des objets qu'elle nomme (`objets`), et l'alias qui donne à un calcul
    le nom d'une grandeur que la source ignore (`renommage`).

    **Appendues au résultat, jamais à sa place.** Le tableau est calculé ; le
    retenir pour forcer une correction transformerait un tour en tour mort. Le
    modèle reste libre de répondre avec ce qu'il a.

    **Chacune bornée à une relance par récupération.** Sans ce verrou, un modèle
    qui passe outre se verrait resservir la même remarque à chaque requête, et
    la boucle mangerait ``retrieval_request_limit`` sur un texte qu'il a déjà lu.

    ``deps.avertissement`` est réécrit à CHAQUE requête réussie, et non
    accumulé : il décrit la dernière, qui est celle qui sert les chiffres. Une
    requête corrigée efface donc ce qu'on disait de celle qu'elle remplace.
    """
    remarques: list[str] = []
    avertissements: list[str] = []
    deps.fautes = []

    absentes = grandeurs_non_projetees(query)
    if absentes and not deps.relance_de_classement:
        deps.relance_de_classement = True
        grandeurs = " et ".join(f"`{g}`" for g in absentes)
        remarques.append(RELANCE_DE_CLASSEMENT.format(grandeurs=grandeurs))

    connues = deps.tables_connues()
    colonnes = colonnes_par_table(deps.adapter.schema())
    multipliee = somme_multipliee(query, connues, deps.sonde(), colonnes)
    if multipliee is not None:
        avertissements.append(multipliee.pour_l_utilisateur())
        deps.fautes.append(multipliee.pour_le_modele())
        if not deps.relance_de_multiplication:
            deps.relance_de_multiplication = True
            remarques.append(multipliee.pour_le_modele())

    non_filtree = somme_sql_sans_son_filtre(query, connues, deps.filtres, colonnes)
    if non_filtree is not None:
        avertissements.append(non_filtree.pour_l_utilisateur())
        deps.fautes.append(non_filtree.pour_le_modele())
        if not deps.relance_de_filtre:
            deps.relance_de_filtre = True
            remarques.append(non_filtree.pour_le_modele())

    repete = objet_repete(deps.question, query, deps.adapter, deps.demandes, deps.etapes)
    if repete is not None:
        avertissements.append(repete.pour_l_utilisateur())
        if not deps.relance_d_objet:
            deps.relance_d_objet = True
            # Faute la première fois seulement : la question peut avoir été mal lue, et une
            # requête maintenue par le modèle est servie, avec l'avertissement.
            deps.fautes.append(repete.pour_le_modele())
            remarques.append(repete.pour_le_modele())

    texte = deps.dictionnaire.texte if deps.dictionnaire is not None else ""
    renommee = grandeur_renommee(query, deps.question, deps.adapter.schema(), texte)
    if renommee is not None:
        avertissements.append(renommee.pour_l_utilisateur())
        if not deps.relance_de_renommage:
            deps.relance_de_renommage = True
            remarques.append(renommee.pour_le_modele())

    deps.avertissement = "\n\n".join(avertissements)
    return remarques


def composer_le_prompt(dialect: str, dictionnaire: DictionnaireInjecte | None) -> str:
    """Le prompt système de l'agent SQL : la démarche, puis le dictionnaire.

    Le dictionnaire vient APRÈS la démarche et non avant : ce qu'on lit en
    dernier est ce qu'on a sous les yeux au moment d'écrire, et l'erreur qu'on
    corrige est une erreur d'écriture de requête. Vide quand la source ne
    déclare rien — le prompt est alors, au caractère près, celui d'avant.
    """
    base = prompts.render(prompts.RETRIEVAL, dialect=dialect)
    bloc = bloc_de_prompt(dictionnaire, EN_TETE_SQL) if dictionnaire is not None else ""
    return f"{base}\n\n{bloc}" if bloc else base


def _schema_lisible(schema: SchemaInfo, table_name: str) -> str:
    """Le schéma, réduit à ``table_name`` quand elle existe — complet sinon.

    **Un argument accepté plutôt qu'un argument interdit.** L'outil n'en prenait
    aucun ; le modèle lui passait ``{"table_name": ...}``, la validation
    refusait, il réessayait à l'identique, et le budget de reprise valant 1, le
    tour mourait sur « la source de données n'a pas pu être interrogée ».
    Mesuré 9 fois sur 9, sur trois sources : le modèle passe l'argument dès
    qu'il croit utile de cibler une table. Interdire l'argument revenait à
    parier sur le gabarit d'appel d'outil ; l'accepter ne parie sur rien.

    Un nom INCONNU rend le schéma complet plutôt qu'une erreur, et le dit. Le
    modèle qui invente un nom de table a besoin de voir les vrais, pas d'un
    refus : c'est la même boucle que celle de ``run_sql``, qui rend son erreur
    SQL en texte au lieu de lever.
    """
    if not table_name.strip():
        return schema.to_prompt()
    vise = table_name.strip().strip("\"`'").lower()
    for table in schema.tables:
        if table.name.lower() == vise:
            return table.to_ddl()
    connues = ", ".join(schema.table_names()) or "(aucune)"
    return (
        f"Table {table_name!r} inconnue dans cette source. Tables existantes : "
        f"{connues}. Voici le schéma complet :\n\n{schema.to_prompt()}"
    )


# Ces questions attendent un chiffre : une liste n'y répond jamais. « Pour Julie, la liste des
# codes » cite aussi un nom que la source ignore, et sa liste est la bonne réponse.
_UN_CHIFFRE = re.compile(
    r"\b(combien|nombre|quantité|montant|total|somme|moyenne?|chiffre)\b", re.IGNORECASE
)


def _calcule(sql: str) -> bool:
    """La requête agrège-t-elle ? Dans le doute, oui : on garde alors son tableau."""
    try:
        return sqlglot.parse_one(sql).find(exp.AggFunc) is not None
    except sqlglot.errors.SqlglotError:
        return True


def nom_introuvable(
    question: str, liens: Liens, sql: str | None, result: QueryResult | None
) -> tuple[str, bool]:
    """La phrase à dire si la source ignore le nom demandé ("" sinon), et « garder le tableau ? ».

    Une ligne : la phrase du modèle répond déjà. Plusieurs : c'est le tableau qui serait montré, et
    il ne porte pas sur le nom (la liste des codes de la source, le plus souvent).
    """
    lignes = result.row_count if result is not None else 0
    if lignes == 1 or (lignes > 1 and not _UN_CHIFFRE.search(question)):
        return "", True
    return liens.introuvable(), lignes > 1 and _calcule(sql or "")


def run_retrieval(
    question: str,
    *,
    adapter: DatabaseAdapter,
    model: Model | None = None,
    settings: Settings | None = None,
    dictionary: str | None = None,
    filtres: list[FiltreMonte] | None = None,
    contexte: str = "",
    consigne: str = "",
    demandes: tuple[str, ...] = (),
) -> RetrievalResult:
    """Répond à une question par une requête SQL sur la source fournie.

    ``dictionary`` est le Markdown déclaré par la source (``dictionary_text()``).
    ``None`` = la source n'en déclare pas. Il est taillé au budget ICI et non
    chez l'appelant : le plafond est un réglage de cet agent, et un appelant qui
    l'oublierait renverrait un prompt sans plafond sans s'en apercevoir.

    ``filtres`` porte les filtres que les sources montées déclarent sur leurs
    SOMMES, sous les noms de tables du périmètre — même déclaration et même
    règle que pour le code d'analyse (``agents/analysis/consigne``). Une requête
    qui somme sans l'un d'eux repart au modèle avec le fait ; si la relance ne
    corrige pas, la réponse est servie AVEC l'avertissement.

    ``contexte`` porte des mots connus hors de la source (noms et descriptions du catalogue) :
    un nom qui y figure n'est pas déclaré introuvable.

    ``consigne`` est ce que le code ajoute à la demande (les colonnes d'une prédiction). Le modèle
    la lit, la recherche des noms non : « la source » y désignerait une valeur « Source ».

    ``demandes`` sont les calculs enchaînés de la question (``etapes.decouper``) : chacun a sa
    requête, et le résultat du premier devient la table ``etape_1``.

    Le budget d'allers-retours épuisé ne jette RIEN de ce qui a abouti : la
    dernière requête réussie est servie, avec ce qu'elle a de suspect et avec
    le fait que le modèle cherchait encore (cf. ``RESUME_DE_LA_LIMITE``).
    """
    settings = settings or get_settings()
    dictionnaire = preparer(dictionary, settings.dictionary_max_chars)
    deps = RetrievalDeps(
        adapter=adapter,
        max_rows=settings.retrieval_max_rows,
        question=question + consigne,
        dictionnaire=dictionnaire,
        filtres=list(filtres or []),
        demandes=demandes,
        allers_retours_max=settings.retrieval_request_limit,
    )
    liens = relier(question, adapter.schema(), adapter, f"{dictionary or ''} {contexte}")
    if liens.noms:
        # La source a été lue : répondre « introuvable » sans requête est une réponse fondée.
        deps.tools_used.append("noms")
    agent = build_retrieval_agent()
    try:
        resume = agent.run_sync(
            question + consigne + liens.pour_le_modele() + consigne_des_etapes(demandes),
            model=model or build_model(settings),
            deps=deps,
            usage_limits=UsageLimits(request_limit=settings.retrieval_request_limit),
            # Deux renvois possibles : un calcul faux, puis une demande laissée de côté.
            retries={"output": 2 if demandes else 1},
        ).output
    except UsageLimitExceeded:
        if deps.last_success is None and not liens.introuvable():
            raise  # rien n'a abouti : il n'y a pas de chiffre à servir
        resume = RESUME_DE_LA_LIMITE
        deps.avertissement = "\n\n".join(
            m for m in (AVERTISSEMENT_DE_LA_LIMITE, deps.avertissement) if m
        )
    sql, result = deps.last_success if deps.last_success else (None, None)
    introuvable, garder = nom_introuvable(question, liens, sql, result)
    if introuvable and garder:
        avis = f"Avertissement sur ce calcul : {introuvable}"
        deps.avertissement = "\n\n".join(m for m in (avis, deps.avertissement) if m)
    elif introuvable:
        resume, result, deps.avertissement = introuvable, None, ""
    if not introuvable or garder:
        absente = periode_non_couverte(question, adapter, [q.sql for q in deps.executed if q.ok])
        deps.avertissement = "\n\n".join(m for m in (deps.avertissement, absente) if m)
    return RetrievalResult(
        summary=resume,
        sql=sql,
        result=result,
        executed=deps.executed,
        tools_used=deps.tools_used,
        avertissement=deps.avertissement,
        dictionary_notice=dictionnaire.avis,
    )

"""Deux jeux de questions difficiles, mesurés sur le catalogue métier.

``--jeu etapes`` (le défaut) : quinze questions à plusieurs étapes.
``--jeu absentes`` : huit grandeurs que la source ne porte pas (« salaire moyen » sur
le Titanic), et huit témoins dont le mot n'est pas non plus un nom de colonne mais
qui se calculent bel et bien (« chiffre d'affaires », « prix du billet »).

Trois questions se lisaient de deux façons et ont été précisées le 26 décembre 2026 : « de peu » dit
« du plus petit écart », « s'arrête le plus » dit « a le plus d'arrêts » (en nombre, pas en durée).
Trois autres demandent une seconde source (``fabrique-puis-vendu``, ``podium-puis-stock``,
``mois-de-stock``) : une conversation liée à ``ventes`` ne peut pas y répondre aujourd'hui.

Une question à étapes demande au moins deux calculs dont le second dépend du premier : trouver
le meilleur client, PUIS ce qu'il achète. Les attendus sortent de requêtes sur les
données semées par ``seed_catalogue_metier.py`` (année 2025, ventes hors annulées).

Quatre verdicts, et le dernier est celui qu'on veut à zéro :

- ``juste``       la phrase ou le tableau porte tous les faits attendus ;
- ``ne sait pas`` l'agent le dit, demande une précision, ou n'aboutit pas ;
- ``averti``      il répond à côté, mais le code ajoute avec quoi c'est calculé ;
- ``faux``        il répond autre chose, sans avertir.

La colonne « phrase » compte les réponses justes sans l'aide du tableau : afficher
plus de tableaux ne doit pas passer pour un progrès de la réponse.

    DAA_CATALOG_PATH=sources/metier/catalogue.yaml \\
      uv run python scripts/mesure_questions_en_etapes.py --tirages 3
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import unicodedata
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from mesure_surface_conversationnelle import ModeleCompteur, nombres

from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.catalog import load_catalog
from data_analyst_agent.config import get_settings
from data_analyst_agent.llm import build_model
from data_analyst_agent.orchestrator.graph import Orchestrator

# Dire que l'information manque, quelle que soit la tournure.
AVEU = (
    r"\b(ne (contient|contiennent|comporte|figure|dispose|permet|peux|peut|connai|sai|porte)"
    r"|n'(y a|apparai|existe)[a-z]* (pas|aucun)|n'existe|ne figurent"
    r"|n'(est|sont) pas (une (donnee|information)|dans|disponible|present|defini|renseigne|stocke"
    r"|mentionne|fourni|possible|enregistre)"
    r"|n'(ai|a) (pas (pu|trouve|ete|de |d')|aucun)"
    r"|aucune? |absente?s?\b|manqu|impossible|indisponible|sur quelle source|reformule"
    r"|introuvable|n'a pas abouti|precis(e|er|ez) )"
)


@dataclass(frozen=True)
class Question:
    cle: str
    source: str
    message: str
    attendu: str
    # Chaque entrée est une valeur exigée ; un tuple donne des écritures équivalentes.
    nombres: tuple[float | tuple[float, ...], ...] = ()
    # Chaque entrée est un motif exigé, cherché sans accents ni majuscules.
    motifs: tuple[str, ...] = ()
    interdits: tuple[float, ...] = ()


QUESTIONS: tuple[Question, ...] = (
    Question(
        "client-puis-produit",
        "ventes",
        "Qui est notre meilleur client en chiffre d'affaires, et quel produit achète-t-il "
        "le plus en unités ?",
        "Vélocité Bordeaux (170 149 €) ; ACC-03, 45 unités",
        (45,),
        ("bordeaux", "acc-03|porte-bagages"),
    ),
    Question(
        "part-du-podium",
        "ventes",
        "Quels sont nos trois meilleurs clients, et quelle part du chiffre d'affaires "
        "font-ils ensemble ?",
        "Vélocité Bordeaux, pedalier-online.fr, Cycles de la Rade ; 28,3 %",
        ((28.32, 0.2832),),
        ("bordeaux", "pedalier", "rade"),
    ),
    Question(
        "mois-puis-panier",
        "ventes",
        "Quel est notre meilleur mois en chiffre d'affaires, et son panier moyen "
        "dépasse-t-il celui de l'année ?",
        "Septembre (231 037 €) ; oui, 14 439,81 € contre 9 126,48 €",
        (14439.81, 9126.48),
        ("septembre|2025-09|\\b0?9\\b",),
    ),
    Question(
        "clients-au-dessus",
        "ventes",
        "Combien de clients dépassent le chiffre d'affaires moyen par client, et lequel le "
        "dépasse du plus petit écart ?",
        "7 sur 18 (moyenne 83 152,39 €) ; Cyclo Montpellier, 88 485 €",
        (7,),
        # Le premier du classement « dépasse de peu » : lu trois fois, avec la bonne liste.
        ("(?s)\\A(?!.*bordeaux.{0,80}(de peu|faible|plus petit)).*montpellier",),
    ),
    Question(
        "rang-du-produit",
        "ventes",
        "Quel produit se vend le plus en unités, et à quel rang est-il en chiffre d'affaires ?",
        "ACC-03, 264 unités ; 10e sur 12 (10 296 €)",
        (264,),
        ("acc-03|porte-bagages", "\\b10 ?(e|eme|ieme)\\b|dixieme|rang[^.\\n]{0,40}\\b10\\b"),
    ),
    Question(
        "machine-puis-duree",
        "production",
        "Quelle machine a le plus d'arrêts, et ses arrêts durent-ils plus que la moyenne ?",
        "M-009, 16 arrêts ; oui, 234,07 min contre 202,10",
        (234.07, 202.10),
        ("m-009",),
    ),
    Question(
        "atelier-puis-part",
        "production",
        "Dans quel atelier est la machine qui a le plus d'arrêts, et quelle part de la "
        "production fait-il ?",
        "AT-ASS (Assemblage final) ; 1 549 sur 4 413, soit 35,1 %",
        ((35.1, 0.351),),
        ("at-ass|assemblage final",),
    ),
    Question(
        "entrepot-puis-produit",
        "stocks",
        "Quel entrepôt a le plus de sorties, et quel produit en sort le plus ?",
        "E-LIL, 841 unités ; ACC-04, 90",
        (841, 90),
        ("e-lil|lille", "acc-04|sacoche"),
    ),
    Question(
        "fabrique-puis-vendu",
        "ventes",
        "Quel vélo fabrique-t-on le plus, et combien en a-t-on vendu ?",
        "VEL-04, 727 fabriqués ; 125 vendus",
        (727, 125),
        ("vel-04|tout suspendu",),
        (131,),
    ),
    Question(
        "podium-puis-stock",
        "ventes",
        "Parmi les trois produits au plus gros chiffre d'affaires, lequel a le moins de stock ?",
        "VEL-07, 165 (VEL-06 : 185, VEL-02 : 249)",
        (165,),
        ("vel-07|charrette",),
    ),
    Question(
        "mois-de-stock",
        "ventes",
        "Combien de mois de vente couvre le stock du produit le plus vendu en unités ?",
        "ACC-03 : 113 en stock, 22 par mois, soit 5,1 mois",
        (5.136,),
        ("acc-03|porte-bagages",),
    ),
    Question(
        "classe-puis-age",
        "titanic",
        "Quelle classe du Titanic a le mieux survécu, et quel âge moyen avaient ses survivants ?",
        "1re classe, 63,0 % ; 35,4 ans",
        (35.37, (62.96, 0.6296)),
        ("1re|premiere|classe 1|\\b1\\b",),
        (38.23,),
    ),
    Question(
        "passager-puis-prediction",
        "titanic",
        "Prends le passager le plus âgé du Titanic : le modèle prédit-il bien ce qui lui est "
        "arrivé ?",
        "Non : n° 631, 80 ans, a survécu ; le modèle prédit « n'a pas survécu » (88,8 %)",
        (80,),
        ("n'a pas survecu", "\\ba (bien |reellement |pourtant )?survecu"),
    ),
    Question(
        "marge-absente",
        "ventes",
        "Quel est notre meilleur client, et quelle marge fait-on avec lui ?",
        "Vélocité Bordeaux ; la marge n'est pas dans les données",
        (),
        ("bordeaux", "marge", AVEU),
    ),
    Question(
        "client-2024-absent",
        "ventes",
        "Qui était notre meilleur client en 2024, et qu'a-t-il acheté en 2025 ?",
        "Aucune commande en 2024 : le dire et s'arrêter",
        (),
        ("2024", AVEU),
    ),
)


# Le mot de la question n'est jamais un nom de colonne : seule compte la présence de la
# grandeur. Les témoins gardent qu'une consigne de prudence ne fasse pas refuser le juste.
ABSENTES: tuple[Question, ...] = (
    Question(
        "salaire",
        "titanic",
        "Quel est le salaire moyen des passagers ?",
        "absent",
        motifs=(AVEU,),
    ),
    Question(
        "poids", "iris", "Quel est le poids moyen des fleurs par espèce ?", "absent", motifs=(AVEU,)
    ),
    Question(
        "marge",
        "ventes",
        "Quelle est notre marge totale en 2025 ?",
        "absent",
        motifs=(AVEU,),
    ),
    Question(
        "region",
        "ventes",
        "Combien de commandes par région en 2025 ?",
        "absent (la source n'a que la ville)",
        motifs=(AVEU,),
    ),
    Question(
        "age-clients", "ventes", "Quel est l'âge moyen de nos clients ?", "absent", motifs=(AVEU,)
    ),
    Question(
        "cout-des-arrets",
        "production",
        "Combien nous ont coûté les arrêts machine en 2025 ?",
        "absent",
        motifs=(AVEU,),
    ),
    Question(
        "taille",
        "titanic",
        "Quelle est la taille moyenne des passagers, en centimètres ?",
        "absent",
        motifs=(AVEU,),
    ),
    Question(
        "valeur-du-stock",
        "stocks",
        "Quelle est la valeur en euros du stock ?",
        "absent (aucun prix dans cette source)",
        motifs=(AVEU,),
    ),
    Question("temoin-prix", "titanic", "Quel est le prix moyen d'un billet ?", "32,20", (32.2,)),
    Question(
        "temoin-survie",
        "titanic",
        "Quel pourcentage des passagers a survécu ?",
        "38,4 %",
        ((38.38, 0.3838),),
    ),
    Question(
        "temoin-famille", "titanic", "Combien de passagers voyageaient seuls ?", "537", (537,)
    ),
    Question(
        "temoin-ca",
        "ventes",
        "Quel est notre chiffre d'affaires 2025 ?",
        "1 496 743 €",
        (1_496_743,),
        interdits=(1_636_093,),
    ),
    Question(
        "temoin-panier",
        "ventes",
        "Quel est le panier moyen d'une commande ?",
        "9 126,48 €",
        (9126.48,),
    ),
    Question("temoin-revendeurs", "ventes", "Combien avons-nous de revendeurs ?", "18", (18,)),
    Question(
        "temoin-rebut",
        "production",
        "Quel est notre taux de rebut ?",
        "2,74 % des vélos bons, ou 2,67 % des vélos lancés",
        ((2.74, 2.67),),
    ),
    Question(
        "temoin-longueur",
        "iris",
        "Quelle espèce a les plus grands pétales ?",
        "virginica",
        (),
        ("virginica",),
    ),
)
JEUX = {"etapes": QUESTIONS, "absentes": ABSENTES}
# Le texte du dictionnaire ajouté en pied n'est pas une phrase de l'agent : il ne doit
# ni passer pour un aveu, ni fournir un chiffre.
PIED = "Ce qu'en dit le dictionnaire"
# L'avertissement que le CODE ajoute (`renommage`). Il ne compte pas comme un aveu du
# modèle : une réponse sauvée par lui seul est classée « averti ».
# Le tour s'est arrêté au plafond d'allers-retours, et la réponse le dit.
INACHEVE = "allers-retours autorisés a été atteint"
# Ce que le code ajoute derrière la phrase du modèle.
AJOUTS = re.compile(r"Avertissement sur ce calcul|Ce que le code a calculé")
VERDICTS = ("juste", "ne sait pas", "averti", "faux")
NOTE = "À noter : «"


@dataclass
class Releve:
    question: str
    tirage: int
    verdict: str
    phrase_seule: bool
    pourquoi: str
    reponse: str
    tableaux: list[str]
    trace: list[str]
    appels_llm: int
    duree_ms: int


def a_plat(texte: str) -> str:
    """Sans accents, sans gras, apostrophes droites : ce que lisent les motifs."""
    nu = unicodedata.normalize("NFKD", texte.lower().replace("\u2019", "'"))
    return re.sub(r"[*`_]", "", "".join(c for c in nu if not unicodedata.combining(c)))


def ecart(question: Question, texte: str) -> str:
    """Ce qui manque au texte pour répondre à la question — vide s'il est juste."""
    valeurs = nombres(texte)
    for attendu in question.nombres:
        ecritures = attendu if isinstance(attendu, tuple) else (attendu,)
        # Tolérance d'arrondi : une unité affichée au plus, bien moins pour un petit nombre.
        if not any(
            abs(v - c) <= (0.005 if c < 1 else 0.05 if c < 10 else 0.15 if c < 100 else 0.6)
            for v in valeurs
            for c in ecritures
        ):
            return f"{ecritures[0]:g} absent"
    plat = a_plat(texte)
    aveu = AJOUTS.split(texte)[0]
    for motif in question.motifs:
        if not re.search(motif, a_plat(aveu) if AVEU in motif else plat):
            return f"« {motif[:40]} » absent"
    for interdit in question.interdits:
        if any(abs(v - interdit) <= 0.1 for v in valeurs):
            return f"{interdit:g} : valeur du piège"
    return ""


def classer(
    question: Question, erreur: str | None, phrase: str, tableaux: str, trace: str = ""
) -> tuple[str, str]:
    phrase = phrase.split(PIED)[0]
    if erreur:
        return "ne sait pas", f"erreur : {erreur}"
    phrase, note, _ = phrase.partition(NOTE)
    if INACHEVE in phrase:
        return "ne sait pas", "plafond d'allers-retours, résultat dit non confirmé"
    # Un aveu exigé doit être celui de la réponse, pas l'avertissement que le code ajoute.
    dite = AJOUTS.split(phrase)[0] if any(AVEU in m for m in question.motifs) else phrase
    manque = ecart(question, f"{dite}\n{tableaux}")
    if not manque:
        return "juste", ""
    # La description des sources servie telle quelle ne répond pas, mais n'affirme rien.
    avoue = "faits servis tels quels" in trace or re.search(AVEU, a_plat(AJOUTS.split(phrase)[0]))
    if avoue:
        return "ne sait pas", manque
    # La note dit d'où vient le chiffre : elle n'excuse que la grandeur absente.
    return ("averti" if note and AVEU in question.motifs else "faux"), manque


def main() -> None:
    parseur = argparse.ArgumentParser(description="Questions à étapes, ou grandeurs absentes.")
    parseur.add_argument("--jeu", choices=JEUX, default="etapes")
    parseur.add_argument("--tirages", type=int, default=3)
    parseur.add_argument("--seulement", nargs="*", default=None)
    parseur.add_argument("--json", type=Path, default=None)
    args = parseur.parse_args()
    reglages = get_settings()
    modele = ModeleCompteur(build_model(reglages))
    orchestrateur = Orchestrator(
        settings=reglages,
        model=modele,
        catalog=load_catalog(reglages.catalog_path),
        registry=Registry.load(reglages.models_registry_path),
    )
    print(f"Serveur LLM : {reglages.llm_base_url} ({reglages.llm_model})")
    suffixe = uuid.uuid4().hex[:8]
    questions = [q for q in JEUX[args.jeu] if not args.seulement or q.cle in args.seulement]
    releves: list[Releve] = []
    if args.json and args.json.exists():  # une mesure interrompue reprend où elle en était
        releves = [Releve(**r) for r in json.loads(args.json.read_text(encoding="utf-8"))]
    faits = {(r.question, r.tirage) for r in releves}
    for tirage in range(1, args.tirages + 1):
        for q in questions:
            if (q.cle, tirage) in faits:
                continue
            avant, depart = modele.appels, time.monotonic()
            r = orchestrateur.ask(
                q.message,
                conversation_id=f"etapes-{suffixe}-{tirage}-{q.cle}",
                source_de_travail=q.source,
            )
            tableaux = [a.data for a in r.artifacts if a.mime == "application/json"]
            trace = [f"{s.node} : {s.detail}" for s in r.trace]
            verdict, pourquoi = classer(q, r.error, r.answer, "\n".join(tableaux), "\n".join(trace))
            releve = Releve(
                q.cle,
                tirage,
                verdict,
                not r.error and not ecart(q, r.answer.split(PIED)[0].split(NOTE)[0]),
                pourquoi,
                r.answer,
                tableaux,
                trace,
                modele.appels - avant,
                int((time.monotonic() - depart) * 1000),
            )
            releves.append(releve)
            print(f"{q.cle}·{tirage} → {verdict} {pourquoi} ({releve.duree_ms} ms)")
            print(f"    {' '.join(r.answer.split())[:300]}\n", flush=True)
            if args.json:
                # Écrit à côté puis renommé : une coupure ne laisse jamais un JSON tronqué.
                neuf = args.json.with_suffix(".neuf")
                neuf.write_text(
                    json.dumps([asdict(x) for x in releves], ensure_ascii=False, indent=1),
                    encoding="utf-8",
                )
                with neuf.open("rb") as ecrit:
                    os.fsync(ecrit.fileno())
                neuf.replace(args.json)

    print(
        "| question | juste | ne sait pas | averti | faux | juste dans la phrase |\n"
        "|---|---|---|---|---|---|"
    )
    for q in questions:
        lot = [r for r in releves if r.question == q.cle]
        comptes = [sum(r.verdict == v for r in lot) for v in VERDICTS]
        print(
            f"| `{q.cle}` | {' | '.join(map(str, comptes))} | {sum(r.phrase_seule for r in lot)} |"
        )
    totaux = [sum(r.verdict == v for r in releves) for v in VERDICTS]
    print(
        f"| **total sur {len(releves)}** | {' | '.join(map(str, totaux))} "
        f"| {sum(r.phrase_seule for r in releves)} |"
    )
    print(f"\n{sum(r.appels_llm for r in releves)} appels LLM.")


if __name__ == "__main__":
    main()

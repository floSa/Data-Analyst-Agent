# data-analyst-agent

Un agent qui répond en français à des questions sur vos données.
Il écrit le SQL ou le Python nécessaire, l'exécute, et rend un chiffre, un tableau ou un graphique.
Tout s'exécute sur votre machine, avec un modèle de langage que vous hébergez.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.2-1C3C3C)
![pydantic-ai](https://img.shields.io/badge/pydantic--ai-2.22-E92063?logo=pydantic&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-1.5-FFF000?logo=duckdb&logoColor=black)

<img src="docs/captures/08-graphique.png" alt="Une demande de graphique par canal de vente, et la réponse de l'agent" width="520">

Données fictives. La démonstration complète tient en [treize questions](docs/DEMONSTRATION.md).

## Ce qu'il fait

- **Interroger** une source Postgres, DuckDB, CSV ou Excel, en lecture seule.
- **Analyser et tracer** : statistiques et graphiques en Python.
- **Croiser** deux sources qui partagent une clé.
- **Expliquer** une donnée, à partir du dictionnaire écrit pour la source.
- **Prédire** avec un modèle de machine learning déclaré, en réclamant les valeurs qui manquent.

## Quelle carte, quel modèle, quel résultat

Mesuré sur une RTX 4060 Ti de 16 Go, avec 60 questions dont la réponse est connue. Il en fallait 54 justes.

| Modèle | Justes sur 60 | Fausses sans avertir | Une réponse sur deux en | Personnes à la fois |
|---|---:|---:|---:|---:|
| **Gemma 4 26B légère, conseillé sur 16 Go** | **57** | 3 | 10,9 s | 1 |
| Qwen3.5 4B, livré par défaut | 48 | 8 | 12,6 s | 1 |
| Gemma 4 E4B | 43 | 14 | 8,3 s | 4 |

Six modèles pour des cartes de 24 Go ont aussi été comparés : aucun ne dépasse 57. Autres cartes, limites, et commande pour recalculer ces chiffres : **[performances](docs/performances.md)**.

## Reprendre ou auditer le projet

1. **Comprendre** ce qu'il fait et comment : [architecture](docs/ARCHITECTURE.md).
2. **Vérifier** ce qu'il vaut, par carte et par modèle : [performances](docs/performances.md), puis les [limites connues](docs/LIVRAISON.md#3-les-limites-connues).
3. **L'installer** et le faire tourner : [installation](docs/INSTALLATION.md), [exploitation](docs/EXPLOITATION.md).
4. **Le modifier** : [développement et tests](docs/DEVELOPPEMENT.md), [dette technique](docs/axes-amelioration.md).

## Comment il est construit

```mermaid
flowchart TD
    U["Question"] --> SYS["Agent système<br/>répond si la question porte<br/>sur les sources ou sur l'agent"]
    SYS --> RAP["Rappel<br/>reprend un résultat<br/>déjà produit"]
    RAP --> PLAN["Planificateur<br/>choisit la capacité et la source"]
    PLAN --> SQL["Récupération<br/>écrit le SQL, contrôlé avant réponse"]
    PLAN --> ANA["Analyse<br/>écrit du Python"]
    PLAN --> INF["Prédiction<br/>appelle un modèle déclaré"]
    SQL --> SRC[("Sources<br/>lecture seule")]
    ANA --> BAC["Bac à sable Docker<br/>sans réseau"]
    SQL --> REP["Réponse"]
    ANA --> REP
    INF --> REP
    SYS -.-> REP
    RAP -.-> REP
```

Les choix qui comptent :

- **Le modèle propose, le code vérifie.** Le SQL est relu avant exécution. Une somme gonflée par une jointure, ou privée du filtre que la source impose, est corrigée ou signalée.
- **Le code Python du modèle est isolé** : un conteneur sans réseau, des données montées en lecture seule.
- **Le sens des données est écrit à côté des données**, dans un dictionnaire par source, pas dans le code.
- **Le modèle de langage est remplaçable** : tout passe par un serveur compatible OpenAI, avec appel d'outils.
- **Une correction n'est gardée que si une mesure la soutient.** La règle de décision est écrite avant l'essai, et plusieurs idées ont été retirées ainsi.

Le détail : [architecture](docs/ARCHITECTURE.md) et [parcours d'une question](docs/parcours-de-l-agent.md).

## Ce qui a été mesuré

Résultats du 26 décembre 2026, avec Qwen3.5-4B. Chaque question est posée plusieurs fois, avant et après la correction. Un programme compare la réponse à la valeur attendue.

| Essai | Réponses | Justes, avant → après | Fausses, avant → après |
|---|---:|---:|---:|
| Questions qui citent un nom (client, produit…) | 80 | 48 → **71** | 16 → **7** |
| Calculs de durée | 96 | 67 → **80** | 8 → **13** |
| Filtre oublié : questions métier | 96 | 85 → **93** | 4 → 2 |
| Filtre oublié : questions jamais posées | 268 | 234 → 242 | 20 → 18 |

Le reste des réponses : « je ne sais pas », ou un chiffre accompagné d'un avertissement.

Comment les lire :

- **Noms cités.** L'agent cherche le nom dans la source avant d'écrire sa requête. La baisse des réponses fausses passe de peu le seuil fixé d'avance.
- **Durées.** Le gain vient entièrement de Postgres ; rien ne change sur DuckDB. L'agent renonce moins souvent, mais se trompe un peu plus : cette hausse n'est pas prouvée, elle est à surveiller. Une relecture à la main compte 11 puis 15 réponses fausses, au lieu de 8 puis 13.
- **Questions jamais posées.** L'écart de 8 réponses peut venir du hasard. L'essai montre que la correction n'abîme rien, pas qu'elle améliore.
- Toutes les données sont fictives. La carte graphique était partagée : aucun temps de réponse n'est publié.

Règles, tableaux complets et essais écartés : [relevé de livraison](docs/releve-de-livraison.md).

## Ce qui ne marche pas encore

- **Des réponses fausses restent plausibles.** Vérifier un chiffre avant de décider avec.
- **« Combien ce client nous a-t-il rapporté ? »** reçoit parfois une description des sources au lieu d'un montant.
- **Les questions en plusieurs étapes** se trompent encore souvent : 24 justes sur 37 questions neuves, contre 13 avant la correction du 27 décembre, et 11 fausses. Pour un chiffre important, poser les étapes une par une.
- **Compter des objets répétés** (« quelle part des commandes contient ce produit ? ») : une réponse sur trois reste fausse sur des questions faites pour ce piège. C'est mieux qu'avant le 27 décembre : 61 justes sur 102, contre 35 ([mesure](docs/releve-de-livraison.md#objets-comptés--second-jugement-retenu-27-décembre-2026)).
- **Une base sans document qui explique ses champs** donne beaucoup d'erreurs : 15 réponses justes sur 48, contre 29 avec un brouillon automatique et 35 avec un texte écrit à la main ([comment l'écrire](docs/donner-le-sens-d-une-base.md)).
- **Une conversation liée à une source** ne consulte pas toujours une autre source quand il le faudrait.
- **Pas d'export** des tableaux et des graphiques, et pas d'ajout de source depuis l'interface.

La liste complète et la suite prévue : [livraison, §3 et §4](docs/LIVRAISON.md#3-les-limites-connues).

## Lancer sur un poste

Il faut [uv](https://docs.astral.sh/uv/), Docker, et un serveur de modèle compatible OpenAI avec appel d'outils.

Créer un fichier `.env` à la racine :

```bash
DAA_LLM_BASE_URL=http://127.0.0.1:8080/v1
DAA_LLM_MODEL=nom-du-modele-servi
DAA_LLM_API_KEY=votre-cle
# seulement en HTTP local
DAA_SESSION_COOKIE_SECURE=false
```

Puis :

```bash
uv sync
docker build -t data-analyst-agent-sandbox:0.1 src/data_analyst_agent/sandbox/image/
uv run python scripts/manage_users.py create alice
uv run uvicorn data_analyst_agent.api.app:app
```

Ouvrir `http://localhost:8000`, se connecter, et demander : « Combien de fleurs par espèce dans iris ? » Réponse attendue : 50 pour chacune des trois.

La source `iris` est un fichier livré. La source `titanic` demande un Postgres ([développement](docs/DEVELOPPEMENT.md)), comme les ventes de la capture ([sources métier](docs/sources-metier.md)).

Pour une installation en service, avec HTTPS et sauvegardes : [installation](docs/INSTALLATION.md).

Les tests : `uv run pytest`. Ils se passent de modèle ; ceux qui demandent Docker sont ignorés s'il est absent.

## Documentation

| Pour | Lire |
|---|---|
| Utiliser l'agent | [Guide utilisateur](docs/GUIDE-UTILISATEUR.md), [démonstration](docs/DEMONSTRATION.md) |
| Brancher ses données | [Ajouter une source](docs/AJOUTER-UNE-SOURCE.md), [donner le sens d'une base](docs/donner-le-sens-d-une-base.md), [rédiger un dictionnaire](docs/rediger-un-dictionnaire-de-source.md) |
| Installer et exploiter | [Installation](docs/INSTALLATION.md), [exploitation](docs/EXPLOITATION.md), [moteur](docs/MOTEUR.md) |
| Comprendre et modifier | [Architecture](docs/ARCHITECTURE.md), [développement](docs/DEVELOPPEMENT.md), [dette technique](docs/axes-amelioration.md) |
| Choisir une carte et un modèle | [Performances](docs/performances.md), [détail du comparatif](docs/petit-ou-gros-modele.md) |
| Juger la qualité | [Livraison](docs/LIVRAISON.md), [relevé de livraison](docs/releve-de-livraison.md), [campagnes de mesure](scripts/README.md) |
| Connaître l'histoire du projet | [Historique](docs/historique/README.md) |

## Licence

Projet sous licence [MIT](LICENSE). Les composants utilisés sont sous licences MIT, BSD ou Apache-2.0 ([liste](docs/ARCHITECTURE.md#9-licences--composants)). Les poids du modèle suivent la licence de leur éditeur.

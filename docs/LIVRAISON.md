# Livraison de la version 1

Ce document décrit la version 1 de data-analyst-agent : son périmètre, sa qualité mesurée, ses limites connues et les étapes suivantes.

| Section | Contenu |
|---|---|
| [1. Périmètre](#1-périmètre) | Ce que fait l'application |
| [2. Qualité mesurée](#2-qualité-mesurée) | Les scores de la version livrée |
| [3. Les limites connues](#3-les-limites-connues) | Ce qui ne fonctionne pas, ou pas toujours |
| [4. Les prochaines étapes](#4-les-prochaines-étapes) | Ce qui est à faire, par ordre d'intérêt pour l'utilisateur |
| [5. Documentation associée](#5-documentation-associée) | Où lire la suite |

## 1. Périmètre

data-analyst-agent est un agent conversationnel d'analyse de données, installé sur site.

- **Sources** : fichiers CSV et Excel, bases Postgres et DuckDB, déclarées dans un catalogue.
- **Interrogation** : l'agent écrit le SQL, jointures comprises, et l'exécute en lecture seule.
- **Analyse** : l'agent écrit du Python (statistiques, graphiques) et l'exécute dans un bac à sable Docker sans réseau.
- **Prédiction** : l'agent appelle un modèle de machine learning déclaré, après avoir validé les attributs.
- **Croisement** : l'agent monte deux sources ensemble et les relie par une clé commune.
- **Contrôle des chiffres** : une somme multipliée par une jointure, ou privée du filtre que la source impose, est renvoyée au modèle pour correction, ou signalée dans la réponse.
- **Questions sur le système** : sources disponibles, capacités, contenu d'une source, ce que la conversation a produit.
- **Reprise** : un tableau ou un graphique produit peut être repris et modifié.
- **Comptes** : chaque compte est cloisonné. Hormis `/health`, aucune route n'est accessible sans session.
- **Modèle de langage** : tout LLM servi sur site derrière une API compatible OpenAI avec appel d'outils. Aucune donnée ne sort de la machine.
- **Matériel** : une carte graphique d'au moins 12 Gio libres pour le moteur, 16 Go de mémoire vive, 45 Go de disque ([INSTALLATION.md](INSTALLATION.md#ressources-matérielles)).

La démonstration de ces capacités : [DEMONSTRATION.md](DEMONSTRATION.md).

## 2. Qualité mesurée

**À lire d'abord : [performances par carte et par modèle](performances.md)**, 28 décembre 2026. Sur une carte de 16 Go, Gemma 4 26B légère donne 57 réponses justes sur 60, le petit modèle 48. Ci-dessous, les campagnes précédentes, avec les petits modèles.

### Avec le modèle central, Qwen3.5-4B (24 décembre 2026)

Le détail et les conditions : [releve-de-livraison.md](releve-de-livraison.md#qwen35-4b-le-24-décembre-2026).

| Campagne | Avant | Après |
|---|---|---|
| Parcours de démonstration, trois formulations | 45/48 et 46/48 | 45/48, puis 46/48 deux fois sur le vrai service |
| Questions métier | 30/36 | **33/36** |
| Questions en plusieurs étapes : justes | 4/45 | **8/45** |
| Questions en plusieurs étapes : fausses | 21/45 | **24/45**, plus 2 averties |
| Questions en plusieurs étapes : « je ne sais pas » ou sans réponse | 20/45 | 11/45 |

Avec le vrai LLM-Service, le 26 décembre, après la correction du filtre oublié ([détail](releve-de-livraison.md#filtre-complété--résultats-26-décembre-2026)) :

| Campagne, 2 à 8 passages | Avant | Après |
|---|---|---|
| Questions métier | 85/96 | **93/96** |
| « Le produit le plus vendu » | 1/8 | **8/8** |
| 67 questions jamais posées : justes | 234/268 | **242/268** |
| 67 questions jamais posées : fausses sans avertissement | 20/268 | 18/268 |
| Parcours de démonstration | 92/96 | 92/96 |

Trois autres essais du 25 décembre n'ont pas été retenus : découper la question en étapes, contrôler les rangs, contrôler les moyennes ([résultats](releve-de-livraison.md#filtre-étapes-rang-et-moyenne--résultats-25-décembre-2026)).

Une correction du 27 décembre change la suite : sur 37 questions neuves en plusieurs étapes (« notre meilleur client, et ce qu'il achète le plus »), **24 réponses justes contre 13 avant**, et 11 fausses contre 17 ([résultat](releve-de-livraison.md#résultat-27-décembre-2026-0-h-06--correction-gardée)). Ces questions ne se comparent pas aux 45 du tableau. Près d'une réponse sur trois reste fausse : pour un chiffre important, poser les deux questions l'une après l'autre.

### Avec Gemma 4 E4B (25 septembre 2026)

Mesures sur la version livrée, contre le moteur en service ce jour-là.
Le détail, question par question : [releve-de-livraison.md](releve-de-livraison.md).

| Campagne | Catalogue | Score |
|---|---|---|
| Parcours de démonstration, trois formulations | démonstration | 48/48 |
| Classement sans mot-clé | démonstration | 10/10 |
| Ouverture de source | démonstration | 16/17 |
| Questions métier | métier | 12/12 |
| Croisement de sources | métier | 13/17 |
| Sources nommées dans la question | métier | 60/60 |
| Choix de source | par défaut | 6/6 |
| Ambiguïté entre deux sources | catalogues d'essai | 2/2 |
| Suite de tests | — | 1 623 tests, couverture 98,94 % |

Les campagnes se lancent une par une : deux mesures simultanées sur le même moteur ne sont pas comparables.
Les commandes de chaque campagne : [scripts/README.md](../scripts/README.md).

## 3. Les limites connues

### Réponses fausses et plausibles

- **Grandeur substituée.** Une grandeur absente de la source peut être remplacée par une voisine. La réponse dit maintenant avec quelle colonne le chiffre est calculé quand le SQL lui donne le nom demandé (« salaire moyen » calculé sur le prix du billet). Elle ne le dit pas si le SQL garde le vrai nom de la colonne, ni quand la réponse vient d'une analyse en Python.
- **Nom cité dans la question.** L'agent cherche le nom dans la source avant d'écrire sa requête. Si une source n'a que des codes, la réponse dit que le nom est introuvable au lieu d'afficher la liste des codes. Deux cas restent faux : « combien X nous a-t-il rapporté ? » peut recevoir une description des sources ; un nom absent écrit sans majuscule n'est pas reconnu.
- **Question en plusieurs étapes.** Une étape juste peut être suivie d'une étape fausse, sans avertissement. Poser les étapes une par une.
- **Phrase du modèle non affichée.** Quand une seule requête rend plusieurs lignes, la réponse se limite à « N lignes retournées ». Si le modèle précisait que la donnée demandée n'existe pas, cette précision est perdue.
- **Prédiction en deux temps.** « Le modèle prédit-il bien ce qui est arrivé au passager le plus âgé ? » reçoit la prédiction seule, sans le sort réel du passager.
- **Extrait au lieu du tout.** Une question qui demande chaque produit peut recevoir un « Top 5 ».
- **Trois sources à la fois.** Sur une question qui croise trois sources, le filtre des commandes annulées peut être perdu.
- **Somme hors d'un `WITH`.** Le contrôle du SQL ne juge pas une somme écrite dans la requête qui entoure un `WITH`.

### Données non consultées

- **Questions croisées en conversation neuve.** Certaines formulations reçoivent l'inventaire des sources au lieu d'une réponse. Sur une conversation déjà liée à une source, les mêmes questions aboutissent.
- **Choix entre deux sources.** « titanic ou iris ? » ne reçoit pas toujours la même réponse.
- **Source non liée.** Une conversation liée à `ventes` ne répond pas à une question qui ne porte que sur `production`. Il faut changer de source en le disant.

### Mémoire

- Le contexte conversationnel retient le tour précédent. Les tableaux et graphiques produits restent disponibles pour toute la conversation.
- Aucune mémoire entre conversations.
- Le contexte trop long est tronqué, du plus ancien au plus récent ; il n'est pas résumé.

### Graphiques

- Un graphique aboutit souvent au dernier des trois essais autorisés.
- La bibliothèque `tabulate` est absente du bac à sable : `DataFrame.to_markdown()` échoue.

### Non traité

- Téléchargement d'un tableau ou d'un graphique.
- Ajout d'une source depuis l'interface.
- Recherche par le sens (aucun index vectoriel).

### Exploitation

- Le redémarrage complet de la machine n'a pas été testé.
- L'accès depuis un poste distant par navigateur n'a pas été testé.
- La migration des conversations antérieures au cloisonnement par compte n'a été testée que sur copie.
- Toutes les sources livrées sont synthétiques.
- Aucun fichier `LICENSE`.

La dette technique, ligne de code par ligne de code : [axes-amelioration.md](axes-amelioration.md).

## 4. Les prochaines étapes

1. **Enrichir le périmètre d'une conversation liée.**
   Une conversation liée à `ventes` doit pouvoir répondre sur `production` quand la question le demande.
   Une première version a été retirée avant la livraison : elle croisait les sources même quand la question n'en demandait qu'une, et le croisement, tronqué à 10 000 lignes, faussait les sommes du catalogue de démonstration.
   Conditions pour la reprendre : ne croiser que si la question porte sur les deux sources, et mesurer le parcours de démonstration avant de conclure.
2. **« Combien X nous a-t-il rapporté ? »** Cette tournure est parfois prise pour une question sur les sources, et aucune requête n'est écrite. C'est la première cause des réponses encore fausses sur les noms (7 sur 80, contre 16 avant) : [résultats](releve-de-livraison.md#noms-cités--résultats-26-décembre-2026). Une correction a été essayée puis retirée : sur 25 questions neuves, aucune réponse fausse avant ni après, et les deux descriptions de sources restent. Il faut d'abord réunir des questions qui échouent vraiment.
3. **Questions en plusieurs étapes.** Découper la question par le code n'a rien donné sur des questions neuves (42/60 contre 40/60). Donnée à toutes les questions, une consigne « une requête par étape » en a fait perdre une simple : [mesure](releve-de-livraison.md#reprendre-la-mesure). Réservée aux questions enchaînées, avec le premier résultat gardé dans une table, elle fait passer les justes de 13 à 24 sur 37. Reste à traiter : première étape fausse, grandeur absente, seconde source ([causes](releve-de-livraison.md#questions-enchaînées--cause-des-échecs-26-décembre-2026)).
4. **Supprimer les réponses fausses et plausibles** listées au §3 : grandeur absente signalée au lieu d'être substituée, toutes les lignes demandées rendues, filtre tenu sur trois sources, somme hors d'un `WITH` contrôlée.
5. **Télécharger un tableau (CSV) et un graphique (PNG)** depuis la page de chat.
6. **Configurer sans réinstaller** : ajout d'une source depuis l'interface, prompts propres à chaque déploiement.
7. **Prolonger la mémoire** : contexte au-delà du tour précédent, résumé plutôt que troncature.
8. **Compléter l'exploitation** : redémarrage de la machine, accès depuis un poste, migration des conversations, `tabulate` dans le bac à sable.
9. **Tenir une charge plus forte**, si le nombre d'utilisateurs dépasse la vingtaine : voir [axes-amelioration.md](axes-amelioration.md#récapitulatif-priorisé).

## 5. Documentation associée

- [Démonstration](DEMONSTRATION.md)
- [Guide utilisateur](GUIDE-UTILISATEUR.md)
- [Ajouter une source](AJOUTER-UNE-SOURCE.md)
- [Installation](INSTALLATION.md)
- [Exploitation](EXPLOITATION.md)
- [Architecture](ARCHITECTURE.md)
- [Relevé de livraison](releve-de-livraison.md)
- [Historique du projet](historique/README.md)

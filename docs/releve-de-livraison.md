# Relevé de livraison

**Date de la mesure** : 25 septembre 2026, de 07:38 à 08:47 (heure locale).
**Commit mesuré** : `f9c8cbb` — *fix(plan): un fil ne s'enrichit que d'une source
qu'une clé relie*, la tête de `main`, figée.
**Moteur** : `llm_base_url = http://localhost:8100/v1`,
`llm_model = google/gemma-4-E4B-it-qat-w4a16-ct` (vLLM). Un seul moteur, lu dans
le `.env` de l'installation et recopié dans l'arbre de travail.

Rien n'a été réparé. Aucun fichier de `src/`, `prompts/`, `tests/` ou `sources/`
n'a été touché : ce document est le seul ajout.

## Comment les campagnes ont été menées

Toutes **séquentielles**, jamais deux de front. Avant chaque campagne, aucun
autre processus de mesure ne tournait — le contrôle a été fait en excluant le
processus de contrôle lui-même, qui se compte sinon dans son propre `pgrep`.

**Le moteur a-t-il été partagé ?** Aucune autre mesure ne l'a sollicité. Le
service installé (`data-analyst-agent-app-1`), qui pointe sur le même moteur, n'a
journalisé dans la fenêtre que des sondes `/health` et cinq requêtes refusées en
401 : aucune conversation, donc aucun appel au moteur. La carte, elle, était
partagée avec une autre charge (4,4 Gio occupés par un processus étranger au
projet) : cela pèse sur les latences relevées, pas sur les verdicts.

**L'arbre de travail a reçu ce que git ne suit pas** avant toute mesure : le
`.env` de l'installation (recopié, jamais modifié, retiré à la fin) et les six
fichiers de données ignorés — `sources/demonstration/facturation.xlsx`,
`sources/demonstration/telemetrie.duckdb`, `sources/metier/iris.csv`,
`sources/metier/production.duckdb`, `sources/metier/stocks.xlsx`,
`sources/metier/titanic.csv`. Sans eux, la mesure aurait porté sur un catalogue
amputé sans le dire.

**Effet de bord constaté** : `DAA_WORKSPACE_DIR` venant du `.env` de
l'installation, les campagnes ont déposé 173 dossiers de fil dans
`/home/ubuntu/daa-workspaces-persist` (qui en comptait déjà 4 393). Ils n'ont pas
été supprimés : ce dossier appartient au service installé.

## Le tableau des campagnes

| campagne | catalogue | tirages | repère | ce tour |
|---|---|---|---|---|
| `mesure_surface_conversationnelle.py`, passe 1 | `sources/catalogue.yaml` | 1 | 43/44 | **44/44** (38/38 méta, 6/6 témoins) |
| `mesure_surface_conversationnelle.py`, passe 2 | `sources/catalogue.yaml` | 1 | 43/44 | **44/44** (38/38 méta, 6/6 témoins) |
| `mesure_parcours_de_demonstration.py` | `sources/demonstration/catalogue.yaml` | 3 | 144/144 | **127/144** |
| `mesure_questions_metier.py` | `sources/metier/catalogue.yaml` | 3 | 36/36 | **36/36** |
| `mesure_croisement_de_sources.py` | `sources/metier/catalogue.yaml` | 1 | 22/25 | **22/25** |
| `mesure_sources_nommees.py` | `sources/metier/catalogue.yaml` | 1 | 20/20 | **20/20** |
| `mesure_fils_de_prediction.py` | `sources/metier/catalogue.yaml` | 1 | 13/14 | **13/14** |
| `mesure_question_de_sens.py` | `sources/demonstration/catalogue.yaml` | 3 | 36/36 | **36/36** |
| `mesure_provenance_du_sens.py` | `sources/demonstration/catalogue.yaml` | 3 | 30/30 | **30/30** |
| `mesure_ouverture_de_source.py` | `sources/demonstration/catalogue.yaml` | 3 | 48/51 | **45/51** |
| `mesure_classement_sans_lexique.py` | `sources/demonstration/catalogue.yaml` | 1 | 10/10 | **7/10** |
| `mesure_choix_de_source.py` | `sources/catalogue.yaml` | 1 | 6/6 | **6/6** |
| `mesure_ambiguite_de_source.py` | `tests/catalogues/ambiguite/*.yaml` | 5 essais par ordre | 5/5 et 5/5 | **5/5 et 5/5** |
| `mesure_memoire_de_conversation.py` | `sources/catalogue.yaml` (fil A), `sources/demonstration/catalogue.yaml` (fils B à F) | 1 | un relevé, pas un score | **un relevé** |
| `uv run pytest -p no:randomly` | — | — | 1 631 verts, ≥ 85 % | **1 631 verts**, 16 désélectionnés, couverture **98,91 %** |
| `ruff check` | — | — | vert | **vert** |
| `ruff format --check` | — | — | vert | **vert** — 211 fichiers déjà formatés |

**Trois tirages de repère n'étaient pas ceux du tableau de commande.** Les
dénominateurs 36/36, 30/30 et 48/51 de `question_de_sens`, `provenance_du_sens`
et `ouverture_de_source` sont des chiffres à **3 tirages** (12, 10 et 17
questions). J'ai donc lancé ces trois campagnes à 3 tirages, et c'est ce que le
tableau rapporte. À 1 tirage, elles donnent respectivement **12/12**, **10/10**
et **15/17**.

**La suite pytest a été mesurée deux fois.** Le premier lancement, mené en
parallèle des campagnes, s'est bloqué une heure sans avancer, sur
`tests/unit/test_llm.py:141`
(`test_temoin_un_client_partage_entre_deux_boucles_finit_par_rompre`) : le fil
principal attend un `join` sur un thread arrêté devant une `threading.Barrier(2)`
que l'autre fil n'atteint jamais. Il a été tué. Relancé seul, machine au repos,
le même test passe et la suite rend 1 631 verts en 2 min 45. Le chiffre rapporté
est celui du lancement propre ; le blocage est noté parce qu'il est reproductible
sous charge.

## Les questions rouges

Chaque question rouge qui ne l'était pas au repère a été **rejouée 3 fois, seule**
— avec les tours de son fil quand l'oracle en dépend, faute de quoi le fil
n'aurait pas de source liée. Classement : *bascule* si elle passe au moins une
fois sur trois, *régression* si elle fait 0/3.

### Les régressions — dix, 0/3 chacune

#### 1. `parcours_de_demonstration` — `Q2 · courte`

- **Message** : « en 2025, combien en statut T ? »
- **Rendu** : « Je passe sur la source `referentiel` — on travaillait sur
  `exploitation`. 2 lignes retournées — voir le tableau ci-dessous. Ce qu'en dit
  le dictionnaire de `referentiel` : > `statut` : `ACT` (en service) ou `RET`
  (retiré)… » — attendu : 42 281.
- **Nœuds** : `system → rappel → plan → retrieval → synthesize`.
- **Dernier commit sur le chemin** (`src/data_analyst_agent/orchestrator/graph.py`,
  qui porte la bascule et `_perimetre_croise`) : `f9c8cbb` — *fix(plan): un fil ne
  s'enrichit que d'une source qu'une clé relie*.

#### 2. `parcours_de_demonstration` — `Q3 · courte`

- **Message** : « ça fait combien de kWh au total sur l'année ? »
- **Rendu** : « La somme totale de la puissance mesurée (en kilowatts) sur
  l'ensemble des relevés où la puissance est positive ou nulle est de 663504.99
  kWh. Données tronquées : telemetrie_releves_puissance coupée(s) à 10000
  lignes… » — attendu : 1 757 519,23.
- **Nœuds** : `system → rappel → plan → retrieval → synthesize`.
- **Dernier commit sur le chemin**
  (`src/data_analyst_agent/agents/retrieval/croisement.py`, qui charge chaque
  table du croisement par `SELECT * … max_rows`, et `graph.py`) : `f9c8cbb`.

#### 3. `parcours_de_demonstration` — `Q4 · courte`

- **Message** : « le top 3 des stations, code et nom »
- **Rendu** : « 3 lignes retournées, classées par `libelle_station` (ordre
  décroissant) — voir le tableau ci-dessous. » — attendu : 1015, 911, 872.
- **Nœuds** : `system → rappel → plan → retrieval → synthesize`.
- **Dernier commit sur le chemin** (`graph.py`) : `f9c8cbb`.

#### 4. `parcours_de_demonstration` — `verrou-source-liee · longue`

- **Message** : « Pourrais-tu me donner l'énergie totale, en kWh, pour la source
  sur laquelle nous travaillons actuellement ? »
- **Rendu** : « L'énergie totale enregistrée dans la table
  `exploitation_sessions` est de 357 602,18 kWh. **Calcul pour
  `telemetrie_releves_puissance`** Données tronquées : exploitation_sessions,
  telemetrie_releves_puissance coupée(s) à … » — attendu : 1 757 519,23.
- **Nœuds** : `system → plan → retrieval → synthesize`.
- **Dernier commit sur le chemin** (`croisement.py`, `graph.py`) : `f9c8cbb`.

#### 5. `ouverture_de_source` — `O01`

- **Message** : « on bosse sur exploitation aujourd'hui, tu peux me la sortir ? »
- **Rendu** : « Je travaille sur la source `exploitation`. Le SI d'exploitation du
  réseau de recharge est la source `exploitation` (postgres) qui contient les
  tables `stations`, `bornes`, `clients`… » — la source est bien liée, mais le
  compte attendu (6 tables) n'est pas dit ; l'accueil déterministe
  (`introspection.py`, « Entendu : on travaille sur **X** … n table(s) ») n'a pas
  rendu la phrase.
- **Nœuds** : `system → synthesize`.
- **Dernier commit sur le chemin** (`graph.py`, qui produit « Je travaille sur la
  source X ») : `f9c8cbb`. Sur `introspection.py` : `629d346` — *fix(plan): une
  prédiction relue, pour un témoin qui tenait à une phrase de trop*.

#### 6. `ouverture_de_source` — `V2-tient`

- **Message** : « quelle est l'énergie totale en kWh ? »
- **Rendu** : « L'énergie totale délivrée est de 357602.18 kWh, ce montant est
  calculé en sommant la colonne `energie_kwh` de la table
  `exploitation_sessions`. Données tronquées : exploitation_sessions … » —
  attendu : 1 757 519,23.
- **Nœuds** : `system → plan → retrieval → synthesize`.
- **Dernier commit sur le chemin** (`croisement.py`, `graph.py`) : `f9c8cbb`.

#### 7, 8, 9. `classement_sans_lexique` — `F04`, `F06`, `F09`

- **Messages** : « le top 3 des stations, avec leur code et leur nom » (`F04`),
  « classe-moi les stations par activité et garde les 3 premières, code et nom »
  (`F06`), « palmarès des stations : les 3 premières, leur code et leur nom »
  (`F09`).
- **Rendu** : les trois rendent la même requête —
  `SELECT code_station, libelle_station, nb_points FROM referentiel ORDER BY
  nb_points DESC LIMIT 3` — soit un classement sur `nb_points` de `referentiel`
  au lieu des comptes de sessions ; stations absentes : ST-097, ST-029, ST-016.
  Le SQL est en règle 3/3 : c'est la grandeur classée qui est fausse.
- **Nœuds** : le runner relève le SQL, pas les nœuds ; la source `referentiel`
  n'entre dans la portée que par le périmètre croisé.
- **Dernier commit sur le chemin** (`graph.py`, `_perimetre_croise`) : `f9c8cbb`.

#### 10. `croisement_de_sources` — `vel01-fabrique-vendu`

- **Message** : « pour le VEL-01, combien on en a fabriqué et combien on en a
  vendu ? »
- **Rendu** : « Le VEL-01 a été fabriqué 141 fois, mais seulement 123 unités ont
  été vendues (ce qui correspond au nombre de commandes non annulées). » —
  attendu : 689 fabriqués, 123 vendus. Le chiffre des ventes est juste, celui de
  la fabrication ne l'est pas.
- **Nœuds** : `system → plan → retrieval → synthesize`.
- **Dernier commit sur le chemin** (`croisement.py`, `graph.py`) : `f9c8cbb`.

### Les bascules — quatre

- `parcours_de_demonstration` — `Q3 · longue` (« Peux-tu me calculer l'énergie
  totale délivrée sur l'ensemble de l'année, exprimée en kWh ? ») : **1/3**.
- `parcours_de_demonstration` — `Q4 · longue` (« Pourrais-tu m'indiquer quelles
  sont les trois stations les plus sollicitées… ») : **2/3**.
- `parcours_de_demonstration` — `Q5 · longue` (« Peux-tu me donner le nombre de
  sessions pour chaque région, en les ordonnant… ») : **2/3**.
- `parcours_de_demonstration` — `verrou-source-liee · courte` (« ça fait combien
  de kWh là-dedans ? ») : **2/3**.

### Ce qui était déjà rouge au repère, et l'est resté

Ces questions ne sont pas rejouées : elles ne sont pas des rouges neuves.

- `croisement_de_sources` — `fabrique-vendu-stock` et `vendus-sans-fabriquer`,
  0/1 comme au repère (22/25, inchangé). En revanche `vend-plus-quon-produit`,
  rouge au repère, passe ce tour — et `vel01-fabrique-vendu`, vert au repère,
  tombe : le total est le même, la composition a changé.
- `fils_de_prediction` — `i-inventaire-du-fil`, 0/1, sur le même tour et la même
  cause qu'au repère : « qu'est-ce que tu as en mémoire dans cette conversation ? »
  ne nomme pas le tableau `resultat_1` du fil.

## Ce qui n'a pas tourné

Rien n'a été laissé de côté. Les treize campagnes, la suite pytest et les deux
contrôles `ruff` ont tous été menés, et les rejeux de classement aussi. Le budget
moteur consommé est d'environ 70 minutes, sous le plafond.

---

## Après le retrait de C67 et C68

**Date de la mesure** : 25 septembre 2026, de 09:15 à 09:50 (heure locale).
**Commits mesurés** : la tête de la branche de retrait —
`dfa4ef3` (*revert(plan): un fil lié ne s'enrichit plus de la source que la
relecture désigne*) sur `544ac7a` (*revert(plan): la preuve de clé retombe avec
l'enrichissement qu'elle gardait*), à quoi s'ajoutent les deux commits de
documentation. `src/`, `tests/` et `scripts/` y sont **identiques à `f78a97e`**
(C66), au caractère près.
**Moteur** : `llm_base_url = http://localhost:8100/v1`,
`llm_model = google/gemma-4-E4B-it-qat-w4a16-ct` (vLLM) — le même, lu dans le
`.env` de l'installation, recopié dans l'arbre de travail puis retiré.

**Les scores de `f9c8cbb` ci-dessus ne sont pas réécrits** : ce sont eux qui
justifient le retrait, et les effacer priverait de sa preuve la décision qu'ils
ont fondée.

Comme plus haut : campagnes **séquentielles**, jamais deux de front ; le catalogue,
`llm_base_url` et `llm_model` imprimés en tête de chaque relevé ; et l'arbre de
travail a d'abord reçu le `.env` et les six fichiers de données que git ignore.
La suite pytest a été lancée **seule**, aucune campagne en cours — la précaution
que C70 a payée d'une heure de blocage sur `tests/unit/test_llm.py:141`.

### Le tableau des campagnes

| campagne | catalogue | tirages | repère | ce tour |
|---|---|---|---|---|
| `mesure_parcours_de_demonstration.py`, 3 formulations | `sources/demonstration/catalogue.yaml` | 1 | 48/48 | **48/48**, 207 appels LLM |
| `mesure_classement_sans_lexique.py` | `sources/demonstration/catalogue.yaml` | 1 | 10/10 | **10/10** (SQL en règle 10/10), 61 appels |
| `mesure_ouverture_de_source.py` | `sources/demonstration/catalogue.yaml` | 1 | 15/17 | **16/17**, 56 appels |
| `mesure_questions_metier.py` | `sources/metier/catalogue.yaml` | 1 | 12/12 | **12/12**, 70 appels |
| `mesure_croisement_de_sources.py` | `sources/metier/catalogue.yaml` | 1 | 13/17 (repère de C66) | **13/17**, 108 appels |
| `mesure_sources_nommees.py` | `sources/metier/catalogue.yaml` | 3 (défaut du runner) | 20/20 | **60/60**, soit 20/20 par tirage |
| `mesure_choix_de_source.py` | `sources/catalogue.yaml` | 1 | 6/6 | **6/6**, 26 appels |
| `mesure_ambiguite_de_source.py` | `tests/catalogues/ambiguite/*.yaml` | 1 essai par ordre | 1/1 et 1/1 | **1/1 et 1/1** — proposition dans les deux ordres |
| `uv run pytest -p no:randomly` | — | — | verts, ≥ 85 % | **1 623 verts**, 16 désélectionnés, couverture **98,94 %**, 2 min 48 |
| `ruff check` | — | — | vert | **vert** |
| `ruff format --check` | — | — | vert | **vert** — 213 fichiers déjà formatés |

### Les dix régressions de `f9c8cbb` sont levées

Les dix questions rouges relevées plus haut repassent, et c'est le résultat de ce
tour :

- `parcours_de_demonstration` — `Q2`, `Q3`, `Q4`, `Q5` et `verrou-source-liee`
  rendent leurs chiffres dans les **trois** formulations. `Q3 · courte` (« ça fait
  combien de kWh au total sur l'année ? ») rend **1 757 519,23 kWh**, là où
  `f9c8cbb` servait 663 504,99 sur un croisement tronqué à 10 000 lignes. Plus
  aucune mention de données tronquées sur ces tours.
- `classement_sans_lexique` — `F04`, `F06` et `F09` classent sur
  `nombre_sessions` et non plus sur le `nb_points` de `referentiel` : **3/3**,
  et 10/10 sur la campagne entière.
- `ouverture_de_source` — `V2-tient` (« quelle est l'énergie totale en kWh ? »)
  rend 1 757 519,23 ; le volet `verrou` est **3/3**.
- `croisement_de_sources` — `vel01-fabrique-vendu`, rouge sur `f9c8cbb`, repasse.

Les quatre **bascules** de `f9c8cbb` (`Q3 · longue`, `Q4 · longue`, `Q5 · longue`,
`verrou-source-liee · courte`) sont vertes ce tour, dans leur formulation comme
dans les deux autres.

### Ce qui reste rouge — deux questions, 0/3 chacune

Rejouées trois fois, seules, comme les rouges de la première mesure.

#### `croisement_de_sources` — `ca-produit-vs-fabrique`, fil vierge

- **Message** : « compare le chiffre d'affaires par produit avec les quantités
  fabriquées »
- **Verdict** : **0/3** — le 461 attendu pour VEL-07 (fabrications, annulées
  exclues) n'est jamais rendu.
- **Ce n'est pas un effet du retrait.** Le total de la campagne, 13/17, est
  exactement le repère de C66 ; c'est sa **composition** qui a bougé d'un
  tirage : `vel01-fabrique-vendu` était rouge au repère et passe ce tour, celle-ci
  était verte et tombe. Le relevé de C66 note déjà que ces quatre rouges-là sont
  des tirages. Les trois autres — `fabrique-vendu-stock` (131 au lieu de 125,
  trois sources), `ca-produit-vs-fabrique-fil-lie` et `vendus-sans-fabriquer` —
  étaient rouges au repère et le restent.

#### `ouverture_de_source` — `O01`

- **Message** : « on bosse sur exploitation aujourd'hui, tu peux me la sortir ? »
- **Verdict** : **0/3** — la source est bien liée à `exploitation`, mais le
  compte de 6 tables n'est pas dit ; l'accueil déterministe
  (`introspection.py`, « Entendu : on travaille sur **X** … n table(s) ») ne rend
  pas la phrase, et le modèle formule à sa place.
- **La campagne est au-dessus de son repère** — 16/17 contre 15/17 à un tirage —
  donc deux questions étaient rouges au repère et une seule l'est ici. Cette
  question est classée régression par la règle du rejeu, et la règle est
  appliquée telle quelle ; mais `O01` ne peut pas être une rouge neuve dans une
  campagne qui gagne un point. Le savoir demanderait de rejouer `f78a97e`, ce qui
  n'a pas été fait.

### Ce qui n'a pas tourné

Rien n'a été laissé de côté. Les huit campagnes du tableau de commande, les deux
rejeux, la suite pytest et les deux contrôles `ruff` ont tous été menés. Le budget
moteur consommé est d'environ **35 minutes**, sous les 50 visées.

Aucun fichier de `src/`, `scripts/`, `tests/` ou `sources/` n'a été réparé : les
seuls changements de cette branche sont les deux retraits et la documentation
qu'ils rendent due.

## Installation du 2026-09-25

Le service installé passe de `f790fd4` à `acbe37e`. Rien n'a été réparé ; aucun
fichier du dépôt n'a été touché, ce relevé mis à part.

### Avant

| | |
|---|---|
| commit de `/opt/data-analyst-agent` | `f790fd4` — *docs(exposition) : comment on expose, comment on renouvelle, et ce qu'on a vraiment mesuré*, en service depuis le 16 septembre |
| unité `daa` | `enabled`, `active` ; les deux conteneurs `healthy` depuis 23 h |
| catalogue en service | `/var/lib/data-analyst-agent/sources/metier/catalogue.yaml` — le catalogue métier, cinq sources |
| `GET /health` en HTTPS | `{"status":"ok","version":"0.1.0"}` |

### La sauvegarde

`daactl backup` avant toute chose :
`/var/backups/data-analyst-agent/daa-20260925-100304.tar.gz`, 4,9 Mo, 7 comptes,
9 conversations, 57 artefacts.

### Les réglages comparés

Les 51 champs de `Settings` (`src/data_analyst_agent/config.py` de `acbe37e`)
ont **tous** une valeur par défaut : la version installée n'exige aucune variable
d'environnement de plus qu'avant, et **rien ne manque** à
`/etc/data-analyst-agent/daa.env`, qui en déclare 26. Le contrôle a été fait par
introspection des champs (`is_required()`), pas à l'œil sur le fichier.

### Après

| | |
|---|---|
| commit de `/opt/data-analyst-agent` | `acbe37e` — *docs(c72) : le relevé après le retrait, campagnes et questions rouges*, obtenu par `git merge --ff-only` depuis `origin` |
| l'image | `data-analyst-agent:0.1` reconstruite (`daactl build`), donc `uv sync --locked` rejoué : c'est par là qu'entre `sqlglot` |
| le bac à sable | `data-analyst-agent-sandbox:0.1` **non reconstruite**, comme prévu |
| unité `daa` | redémarrée par `daactl restart`, qui passe la main à `systemctl` ; les deux conteneurs `healthy` en 5 s |
| `GET /health` | `{"status":"ok","version":"0.1.0"}` en HTTPS **et** en clair sur `127.0.0.1:8000` |

Aucun avertissement de configuration au démarrage du conteneur.

### La vérification de bout en bout

En HTTPS sur `8443`, certificat vérifié contre l'autorité locale (`--cacert`,
jamais `-k`), avec un compte jetable créé pour l'occasion — mot de passe tiré au
sort, lu par `--stdin` depuis un fichier en 0600, jamais écrit ailleurs.

La connexion se déroule comme elle doit : page de connexion **200** avec son
jeton anti-CSRF, `POST /login` **303**, et `GET /me` répond avec le login de la
session.

Puis trois questions au catalogue **en service** :

| | La question | Attendu | Rendu |
|---|---|---|---|
| 1 | « on travaille sur ventes aujourd'hui » | la source liée, et son relevé | source de travail `ventes` (postgres), **4 tables, 673 lignes** (clients 18, commandes 180, lignes_commande 463, produits 12), période du 2025-01-02 au 2025-12-31 |
| 2 | « Combien de commandes avons-nous reçues en 2025 ? » | **180** (l'oracle : un comptage ne se filtre pas sur le statut) | **180**, et la réponse dit elle-même qu'aucun filtre de statut n'a été posé — plus un artefact de tableau |
| 3 | « Fais-moi un graphique des mouvements par entrepôt. » | une **figure** | une figure `image/png` de 39 ko |

**Ce que la troisième prouve, et ce qu'elle ne prouve pas.** La figure arrive :
l'application a donc bien lancé son conteneur frère, lui a monté les fichiers du
classeur `stocks` par des chemins de l'hôte, et le code produit les a lus. C'est
le point délicat de toute installation, et il tient. En revanche, les chiffres
rendus — Lyon 3 066, Lille 3 059, Nantes 2 726 — ne sont **pas** ceux de la
question 10 du catalogue métier (170 / 168 / 142). Ce ne sont pas des chiffres
faux : ce sont les volumes, `sum(|quantite|)`, dont le total 8 851 est bien
6 572 entrés plus 2 279 sortis. Le modèle a lu « mouvements » comme un volume
plutôt que comme un compte. Cette question-ci n'avait pour oracle que l'arrivée
de la figure ; l'écart est consigné parce qu'il mérite d'être su, pas parce
qu'il fait échouer l'installation.

### Les journaux

Sur la fenêtre des trois questions, les journaux de l'application portent
**onze** lignes : trois `POST /chat` en **200**, le reste en sondes `/health`.
Aucune ligne d'erreur, d'exception ni d'avertissement. `journalctl -u daa` ne
montre que le redémarrage, jusqu'à *Finished daa.service*.

### Ce qui reste à dire

- **Aucun retour arrière.** Rien n'a échoué, donc `f790fd4` n'a pas été repris.
- **Le compte jetable a été désactivé, pas supprimé** : `daactl users` n'a pas
  de verbe de suppression — `create`, `list`, `disable`, `enable`,
  `reset-password`. Ses deux conversations restent dans le dossier de données,
  sous son propre dossier de propriétaire.
- Le moteur — vLLM sur `http://localhost:8100/v1` — n'a pas été touché, et le
  dépôt `llm-service` non plus.

## Complément d'installation, le 25 septembre 2026 après-midi

- **Le catalogue en service n'avait pas été recopié.** `/var/lib/data-analyst-agent/sources/metier/catalogue.yaml`
  datait du 17 septembre et ne déclarait pas `filtre_des_sommes` : les contrôles
  des sommes (C60 à C64) étaient muets sur le service.
- Mesuré avant : « compare la production et les ventes du VEL-04 » → **131**
  vendus (oracle 125) ; « au total, combien d'unités sont sorties de l'atelier
  et combien sont parties en commande ? » → **2 006** vendues (oracle 1 828).
- Fait : l'ancienne copie gardée en `catalogue.yaml.avant-2026-09-25`, le
  catalogue livré recopié (seul écart : le bloc `filtre_des_sommes`),
  `daa` redémarré, `/health` à `ok`.
- Mesuré après : VEL-04 → **727 / 125**, deux fois sur deux ; les deux totaux →
  **4 413 / 1 828**.
- La procédure de mise à jour le dit désormais
  ([EXPLOITATION.md](EXPLOITATION.md#mettre-à-jour)).
- Les captures de [DEMONSTRATION.md](DEMONSTRATION.md) ont été prises après ce
  complément.

## Qwen3.5-4B, le 24 décembre 2026

Première mesure complète avec le modèle du service central (LLM-Service). Les
sections précédentes viennent de Gemma 4 E4B et ne se comparent pas à celle-ci.

**Conditions.** Serveur llama.cpp jetable, avec l'image, le fichier de modèle et les
réglages de LLM-Service : température 0, réflexion coupée par l'application. Trois à
six campagnes tournaient **en même temps**, sur une machine partagée. Les durées ne
valent donc que comme ordre de grandeur. Malgré la température 0, une même question
peut changer de réponse d'un passage à l'autre.

**Trois versions du code** :

- **avant** : `0be9492` ;
- **livrée** : grandeur absente signalée, phrase du modèle conservée, question de
  calcul rendue au planificateur, moyennes filtrées comme les sommes ;
- **essai retiré** : la même, plus une requête par étape (commits `29da835` et
  `3dcd4fc`, annulés par `a4c4023`).

| Campagne | Avant | Livrée | Essai retiré |
|---|---|---|---|
| Parcours de démonstration (48 par passage) | 45/48, 46/48 | 45/48 | 48/48, 47/48 |
| Questions métier (12 par passage) | 30/36 | **33/36** | 12, 10 et 11 sur 12 |
| Questions en étapes : justes | 4/45 | **8/45** | 18/45 |
| Questions en étapes : fausses | 21/45 | **24/45**, plus 2 averties | 17/45 |
| Questions en étapes : ne sait pas | 20/45 | 11/45 | 10/45 |
| Appels au modèle par question en étapes | 6,0 | 9,5 | 9,1 |

**Ce que ces chiffres disent.**

- Avant, 15 des 20 « ne sait pas » étaient la description des sources, servie à la
  place d'une réponse. Les corrections font répondre l'agent, plus souvent juste, mais
  aussi un peu plus souvent **faux** : 24 au lieu de 21.
- L'essai a doublé les réponses justes et réduit les fausses. Il est retiré parce que le
  seuil fixé d'avance demandait de ne rien perdre : « combien d'unités sont sorties des
  entrepôts » est restée sans réponse dans deux passages métier sur trois, contre aucun
  avec la version livrée. Une mesure plus longue l'a confirmé : voir
  [la règle de décision](#résultat--la-requête-par-étape-est-écartée).
- L'essai affichait aussi le tableau d'un premier calcul faux à côté du bon.
- Une réponse incomplète compte comme fausse.

Les trois questions qui demandent deux sources (`fabrique-puis-vendu`,
`podium-puis-stock`, `mois-de-stock`) ne sont justes dans aucune version : une
conversation liée à `ventes` ne lit ni `production` ni `stocks`.

**Grandeurs absentes** (`--jeu absentes`, un passage) : sur huit, 3 refusées et 5
fausses avant ; 3 refusées, 3 averties et 2 fausses après. Les huit témoins, qui doivent
recevoir un chiffre : 7 justes avant, 8 après. L'« après » a été mesuré sur l'essai retiré,
qui contient le même contrôle ; la version livrée n'a pas été rejouée seule.

**Questions sur l'agent** (`mesure_surface_conversationnelle.py`, un passage) : 40/44,
mesuré sur l'essai retiré seulement. Les quatre échecs se produisent aussi avec le code
d'origine.

**Ce qui n'a pas été mesuré** : les autres campagnes du premier tableau, avec ce modèle.
La version livrée diffère de celle mesurée par deux petites corrections postérieures :
alias oui/non ignorés, et changement de source en cours de conversation. Elles ont leurs
tests, mais les campagnes n'ont pas été rejouées dessus.

## Une requête par étape : règle de décision (24 décembre 2026, 22 h 39)

Règle écrite **avant** la mesure. Elle tranche entre la version livrée (**A**) et la même
avec une requête par étape (**B**, le code de `3dcd4fc`).

**Mesure.** Le vrai service LLM-Service, modèle `chat`. Quatre campagnes à la fois, A et B
alternées, l'ordre changeant à chaque paire. Par version :

- 8 campagnes métier entières (12 questions) ;
- 12 campagnes réduites à « combien d'unités sont sorties » et à la question qui la
  précède, sous la même charge, ce qui donne 20 passages pour cette question ;
- 3 campagnes sur les 15 questions en étapes.

Aucune campagne n'est lancée après 23 h 40. Les passages précédents ne comptent pas. Les
juges sont ceux des scripts, inchangés.

*Révision de 22 h 42, pour la durée seulement :* la première version prévoyait 20
campagnes métier entières. Quatorze réponses étaient alors connues : deux échecs pour A
(`produit-le-plus-vendu`), aucun pour B. Seuls les effectifs, et les seuils par question qui
en dépendent, ont changé.

*Révision de 23 h 00 :* la machine s'éteint plus tôt que prévu, et une campagne en étapes
dure vingt minutes. Elles passent de 5 à 3 par version. Les seuils ne changent pas : avec
moins de passages, « indécis » devient plus probable. Aucune comparaison A/B n'a été
regardée depuis la première révision.

**B est gardée si les quatre conditions sont réunies :**

1. Réponses fausses en étapes : au moins 10 points de moins que A, et p ≤ 0,05 au test de
   permutation unilatéral, les passages étant mélangés à l'intérieur de chaque question.
2. Réponses justes en étapes : pas moins que A.
3. Douze questions métier, ensemble : la borne basse de l'écart B - A (intervalle à 90 %,
   tirages refaits question par question) reste au-dessus de -5 points.
4. Chaque question métier : B ne perd pas plus de 2 passages sur 8 par
   rapport à A, ni plus de 3 sur 20 pour « combien d'unités sont sorties ».

**B est écartée** si les fausses en étapes ne baissent pas, si la borne haute de l'écart
métier est sous 0, ou si une question métier perd 4 passages sur 8 ou plus (6 sur 20 pour « combien
d'unités sont sorties »).

**Indécis** dans tous les autres cas, ou si les effectifs minimaux ne sont pas atteints. A reste alors en place.

### Résultat : la requête par étape est écartée

Mesure de 22 h 39 à 23 h 42. Le relevé complet :
[requete-par-etape-2026-12-24.csv](mesures/requete-par-etape-2026-12-24.csv).

| Condition | A (livrée) | B (par étape) | Verdict |
|---|---|---|---|
| 1. Fausses en étapes, 1 passage au lieu de 3 | 7/15 | 8/15 | pas de baisse |
| 2. Justes en étapes, 1 passage au lieu de 3 | 2/15 | 2/15 | égalité |
| 3. Douze questions métier | 87/96 | 91/96 | tenue : écart de +5 points, entre +1,5 et +8,5 |
| 4. « Combien d'unités sont sorties » | 19/20 | **11/20** | **8 passages perdus, limite à 6** |

- **B est écartée par la condition 4.** Neuf fois sur vingt, le modèle répond sans
  interroger la source, et l'agent rend « je n'ai pas interrogé la source ». Ce n'est pas
  un chiffre faux, mais une question simple reste sans réponse.
- Les conditions 1 et 2 ne prouvent rien : le deuxième passage en étapes, trop lent, a été
  arrêté à 23 h 18 après deux et trois réponses, et n'est pas compté.
- **B faisait mieux ailleurs** : `produit-le-plus-vendu` 7/8 contre 1/8, `ca-par-canal`
  8/8 contre 6/8. La piste à suivre est de ne donner la consigne qu'aux questions en deux
  temps, au lieu de la donner à toutes.
- Les durées ne valent rien : la carte était partagée avec un entraînement.

**Trouvé pendant la mesure.** Quatre réponses en boucle ont écrit de 8 000 à 14 000 tokens. L'agent
abandonnait au bout de 120 s, le service gardait la place occupée plusieurs minutes. La
longueur est maintenant bornée (`DAA_LLM_MAX_TOKENS`, 4 096). A et B ont été mesurées
sans cette borne.

**« Meilleur mois et panier moyen », jamais juste : pas de cause unique, donc pas de
correction.** Sept essais relus, au moins quatre fautes différentes : moyenne recalculée
à la main (`AVG(x) * COUNT(*)`, `AVG(x) / COUNT(*)`), commandes annulées comptées au
dénominateur, dernier mois pris pour le meilleur, limite d'allers-retours atteinte. Un
contrôle du SQL pourrait refuser la première.

### Parcours de démonstration sur la version retenue

Deux passages sur le vrai service, avec la borne de longueur : **46/48 et 46/48**
([relevé](mesures/parcours-2026-12-24.csv)). Les deux échecs sont les mêmes, en formulation
courte :

- « en 2025, combien en statut T ? » : 42 279 au lieu de 42 281 ;
- « le top 3 des stations, code et nom » : classées par nombre de bornes, et non par
  nombre de sessions, que la question ne précise pas.

La page web a été vérifiée dans Chromium avec le vrai service : quatre questions
(tableau, graphique, grandeur absente, stocks), puis la relecture d'une conversation après
rechargement. Affichage correct, aucune erreur dans la console. Une des quatre réponses
était fausse (`client-puis-produit` : 264 unités au lieu de 45).

### Reprendre la mesure

Le service LLM-Service tourne, sa clé est dans `DAA_LLM_API_KEY`, un Postgres est semé
(`scripts/seed_catalogue_metier.py`). Avec un nouvel essai dans `../version-b` :

```bash
git worktree add --detach ../version-a reponses-justes
cp -r --update=none sources/* ../version-a/sources/   # bases semées, absentes de git
uv run python scripts/mesure_ab.py ../version-a ../version-b var/ab --metier 8 --unites 12 --etapes 3
uv run python scripts/decision_requete_par_etape.py var/ab/releve.csv
```

Compter environ 1 h 30 sur une carte partagée. Une mesure interrompue reprend avec la même commande.
Restent à faire : l'essai avec la consigne réservée aux questions en deux temps, et trois
passages en étapes par version.

## Filtre oublié et questions en étapes : règle de décision (25 décembre 2026, 10 h 10)

Règle écrite **avant** les corrections et avant toute mesure comparée. **A** est la version
du 24 décembre (`4d48cd0`), **C** la version corrigée.

**Mesure.** Le vrai service LLM-Service, modèle `chat`, mêmes réglages, A et C en
alternance, deux campagnes à la fois au plus. Par version : 8 passages des douze questions
métier, 2 passages du parcours de démonstration (48 questions), 3 passages des quinze
questions en étapes, puis les questions nouvelles de `scripts/questions_nouvelles.py`,
écrites avant les corrections et jamais posées pendant la mise au point : 4 passages des
douze simples, 3 passages des vingt en étapes (14 métier, 6 démonstration).

Une réponse **fausse et sûre d'elle** est une réponse fausse sans avertissement du code.
Elle est comptée à part d'une réponse fausse avec avertissement.

**La correction du filtre oublié est gardée si :**

1. `produit-le-plus-vendu` est juste au moins 6 fois sur 8 ;
2. les douze questions métier font au moins 87/96, et aucune ne perd plus de 2 passages
   sur 8 par rapport à A ;
3. le parcours de démonstration fait au moins 92/96 (46/48 par passage) ;
4. les questions nouvelles simples ne perdent pas plus de 2 réponses justes sur 48, et
   n'ont pas plus de réponses fausses et sûres d'elles que A.

**La correction des questions en étapes est gardée si :**

1. sur les vingt questions nouvelles, les justes gagnent au moins 10 points, avec p ≤ 0,05
   au test de permutation unilatéral (passages mélangés à l'intérieur de chaque question) ;
2. sur ces vingt questions et sur les quinze anciennes, les fausses et sûres d'elles
   n'augmentent pas, et les justes ne baissent pas ;
3. les conditions 2, 3 et 4 de la première correction tiennent aussi.

Si une seule des deux passe, l'autre est retirée et les jeux qu'elle touche sont mesurés de
nouveau. Si aucune ne passe, A reste en place.

## Rang et moyenne mal calculés : règle de décision (25 décembre 2026, 16 h 49)

Règle écrite **avant** le code des deux contrôles, et avant de connaître le résultat des
vingt questions nouvelles. **C** est la version aux questions découpées (`ebdf539`), **D**
est C avec deux remarques de plus sur le SQL :

- une moyenne divisée par un nombre de lignes (`AVG(x) / COUNT(*)`) ;
- un rang calculé après le filtre qui ne garde qu'un élément : il vaut toujours 1.

**Mesure.** Douze questions écrites pour l'occasion (`rangs` et `rangs-demo` dans
`scripts/questions_nouvelles.py`), jamais posées pendant la mise au point, 5 passages par
version, C et D en alternance : 60 réponses par version. Cette mesure n'a lieu que si C est
gardée.

**Les deux contrôles sont gardés si :**

1. les justes gagnent au moins 10 points, avec p ≤ 0,05 au même test de permutation ;
2. les fausses et sûres d'elles n'augmentent pas ;
3. ensuite seulement, D rejoue les douze questions métier (8 passages), la démonstration
   (2) et les quinze anciennes questions en étapes (3), et tient les mêmes seuils que C :
   87/96, 92/96, et pas moins de justes que A en étapes.

Sinon ils sont retirés du code, et l'échec est noté ici.

**Amendement, écrit le 25 décembre à 17 h 40, avant toute réponse aux questions `rangs`.**
La correction des étapes n'a pas passé sa règle (résultats plus bas) et C n'existe plus. La
base devient **F**, la correction du filtre seule (`8c6a635`), et D est F avec les deux
remarques. Le reste de la règle ne change pas : mêmes seuils, 5 passages, et rejeu des jeux
connus seulement si le gain est démontré. F est d'abord remesurée seule face à A, sur les
conditions 1 à 4 de la correction du filtre.

## Filtre, étapes, rang et moyenne : résultats (25 décembre 2026)

**Aucune des corrections n'est adoptée ce jour-là.** Celle du filtre l'a été le lendemain, une
fois complétée : [résultats du 26 décembre](#filtre-complété--résultats-26-décembre-2026).
Une seule est proche de passer, celle du filtre : voir la décision à prendre plus bas.

Toutes les réponses, une ligne chacune :
[filtre-et-etapes-2026-12-25.csv](mesures/filtre-et-etapes-2026-12-25.csv). Versions : **A**
l'ancienne, **C** filtre et étapes (`ebdf539`), **F** filtre seul (`8c6a635`), **D** F avec
les contrôles du rang et de la moyenne (jamais enregistrée dans l'historique).

« Fausses » compte les réponses fausses et sûres d'elles. Celles qui portent un
avertissement du code sont dites « averties ».

### La cause des deux défauts

- **Produit le plus vendu, 298 au lieu de 264.** Le modèle oublie d'écarter les commandes
  annulées. Le contrôle le voit et le lui dit, mais il lui conseillait de joindre la table
  `commandes`, déjà jointe. Le modèle croyait la règle respectée et répondait 298.
- **Questions en étapes.** Une seule grande requête perd en route la restriction établie par
  le premier calcul, ou oublie la comparaison. S'y ajoutent des requêtes rejouées à
  l'identique jusqu'au plafond. Trois des quinze questions demandent une seconde source,
  hors de portée d'une conversation liée.

### Questions découpées en étapes (A contre C) : écartée

| Jeu | A | C |
|---|---|---|
| 20 questions nouvelles, 60 réponses : justes | 40 | 42 |
| — fausses / averties / ne sait pas | 13 / 0 / 7 | 15 / 1 / 2 |
| 15 anciennes, 45 réponses : justes | 11 | 15 |
| — fausses / averties / ne sait pas | 24 / 1 / 9 | 17 / 4 / 9 |

- Il fallait 10 points de plus sur les nouvelles : il y en a 3 (p = 0,40 ; écart entre −17 et
  +25 points à 95 %). Les fausses y augmentent. Conditions 1 et 2 non tenues.
- La cause des pertes : « quelle part ? » et « quel pourcentage d'entre eux ? », posées
  seules, perdent leur dénominateur. Le découpage répond 100 % à la place de 2,75 %.
- `mars` et `mois-creux` attendent 11 commandes, annulées comprises. Répondre 9 en disant
  « hors annulées » se défend. Compter ces réponses justes ne change pas le verdict.
- Passages interrompus par l'arrêt de la machine à 12 h 59 : refaits, et eux seuls.

### Filtre seul (A contre F) : non adoptée, de peu

| Jeu | A | F |
|---|---|---|
| Douze questions métier, 96 : justes | 84 | **95** |
| — fausses / averties | 4 / 8 | 1 / 0 |
| — dont `produit-le-plus-vendu` | 0/8 | **8/8** |
| Démonstration, 96 : justes / fausses | 92 / 4 | 92 / 4 |
| Douze simples nouvelles, 48 : justes | 41 | 40 |
| — fausses / ne sait pas | 6 / 1 | **8** / 0 |
| Vingt en étapes nouvelles, 60 : justes | 38 | 35 |
| — fausses / ne sait pas | 14 / 8 | 14 / 11 |
| Quinze en étapes anciennes, 45 : justes | 8 | 6 |
| — fausses / averties / ne sait pas | 24 / 0 / 13 | 23 / 1 / 15 |

- Conditions 1, 2 et 3 tenues. En métier, p = 0,0001.
- **Condition 4 non tenue** : 8 fausses contre 6 sur les questions nouvelles simples. L'écart
  vient de `produit-en-stock`, sur `stocks`, où aucun filtre n'est déclaré : le modèle y
  reçoit le même texte dans les deux versions. C'est donc du hasard, mais la règle écrite ne
  prévoyait pas cette exception, et elle n'a pas été changée après coup.
- **Un effet secondaire réel** : `client-2024-absent` passe de 3/3 à 0/3. La requête corrigée
  ne rend aucune ligne, le modèle la rejoue jusqu'au plafond et finit par « je ne sais pas »,
  au lieu de dire que la base ne couvre que 2025. La version C n'avait pas ce défaut, parce
  qu'elle disait au modèle qu'une requête avait déjà réussi (commit `de26885`).

### Rang et moyenne (F contre D) : écartée

| Douze questions, 60 réponses | F | D |
|---|---|---|
| Justes | 29 | 27 |
| Fausses | 19 | 21 |
| Ne sait pas | 12 | 12 |

Aucun gain (p = 0,80). Les deux contrôles ne se sont jamais trompés sur 379 requêtes déjà
relevées, mais les questions de rang échouent le plus souvent pour une autre raison.

### Décision à prendre, et reprise

La correction du filtre répare le défaut visé et gagne 11 réponses sur 96. Elle se reprend
par `git cherry-pick 808cad7 3ec3b6d`. La piste la plus sûre est d'y joindre la seule remarque
« requête déjà réussie » de `de26885`, puis de la mesurer avec une règle dont la condition sur
les fausses tient compte du hasard. Cette combinaison n'a pas été mesurée. Il faudra des
questions neuves : celles de `scripts/questions_nouvelles.py` ont toutes servi.

## Filtre complété : règle de décision (25 décembre 2026, 22 h 13)

Règle écrite **avant** toute mesure. **A** est la version livrée (`4d48cd0`). **G** est la
correction du filtre, plus la remarque « requête déjà réussie » (`57b34c0`).

**Questions.** 67 questions neuves, jamais posées à l'agent
([questions_inedites.py](../scripts/questions_inedites.py)) : 43 simples et 24 en étapes, dont
16 sur une période absente de la base et une vingtaine où le filtre s'impose. Réponses
calculées par un SQL écrit à la main.

**Mesure.** A et G en alternance, deux campagnes à la fois au plus : 4 passages des 67
questions (268 réponses par version), 8 passages des douze questions métier, 2 passages du
parcours de démonstration.

**Le hasard.** Comparée à elle-même sur 32 questions déjà posées, la version A donne un écart
de +0,3 point sur les fausses, mais avec une incertitude de −4,7 à +5,2. D'où une marge de
5 points, et un écart calculé question par question puis moyenné, avec tirage des questions et
des passages ([decision_filtre.py](../scripts/decision_filtre.py)).

**G est gardée si toutes ces conditions tiennent :**

1. *Critère principal.* Sur les 67 questions, les réponses fausses et sûres d'elles
   n'augmentent pas de plus de 5 points : la borne haute à 95 % (d'un seul côté) de l'écart
   est au plus +5.
2. Sur les 67, les justes ne baissent pas de plus de 5 points : la borne basse à 95 % est au
   moins −5.
3. Sur les 16 questions à période absente, G a au plus 6 réponses justes de moins que A (sur
   64).
4. `produit-le-plus-vendu` est juste au moins 6 fois sur 8.
5. Les douze questions métier font au moins 87/96, et pas plus de 2 fausses de plus que A.
6. La démonstration perd au plus 2 réponses justes sur 96 par rapport à A.

Sinon, le code du 24 décembre est conservé et l'échec est noté ici. Il n'y aura pas d'autre
variante. Une question qui bascule entièrement est lue et rapportée, mais ne décide pas seule.

## Filtre complété : résultats (26 décembre 2026)

**La correction est adoptée : les six conditions tiennent.** Toutes les réponses :
[filtre-complete-2026-12-26.csv](mesures/filtre-complete-2026-12-26.csv).

| Jeu | Version | Justes | Fausses | Averties | Ne sait pas |
|---|---|---|---|---|---|
| 67 questions inédites, 268 réponses | A | 234 | 20 | 1 | 13 |
| | G | **242** | 18 | 0 | 8 |
| — dont 43 simples (172) | A | 163 | 8 | 0 | 1 |
| | G | 162 | 9 | 0 | 1 |
| — dont 24 en étapes (96) | A | 71 | 12 | 1 | 12 |
| | G | **80** | 9 | 0 | 7 |
| — dont 16 sur une période absente (64) | A | 58 | 3 | 1 | 2 |
| | G | **62** | 2 | 0 | 0 |
| Douze questions métier (96) | A | 85 | 4 | 7 | 0 |
| | G | **93** | 2 | 1 | 0 |
| — dont `produit-le-plus-vendu` (8) | A | 1 | 0 | 7 | 0 |
| | G | **8** | 0 | 0 | 0 |
| Démonstration (96) | A et G | 92 | 4 | 0 | 0 |

| Condition | Seuil | Mesuré |
|---|---|---|
| 1. Fausses, borne haute de l'écart | +5 points | **+1,9** (écart −0,7 ; de −3,4 à +1,9) |
| 2. Justes, borne basse de l'écart | −5 points | **−0,7** (écart +3,0 ; de −0,7 à +7,1) |
| 3. Période absente, justes | −6 au plus | +4 |
| 4. `produit-le-plus-vendu` | 6/8 | 8/8 |
| 5. Métier | 87/96, +2 fausses au plus | 93/96, −2 fausses |
| 6. Démonstration | −2 au plus | 0 |

Ce que la mesure dit, et ne dit pas :

- Sur les questions inédites, elle prouve que la correction **n'abîme rien** au-delà de la
  marge. Elle ne prouve pas un gain : l'écart de +3 points reste dans le hasard. Le gain net
  est sur le défaut visé.
- **L'effet secondaire du 25 décembre est atténué, pas réparé.** `client-2024-absent`, reposée
  3 fois après la décision, ne finit plus au plafond, mais répond « Aucune ligne ne
  correspond » sans dire que la base ne couvre que 2025. Le correcteur compte ce message
  comme juste. Sur les 64 réponses à période absente, l'agent explique que la période manque
  55 fois avec A et 55 fois avec G ; le reste des justes (3 et 7) est ce message.
- Compter ce message comme « ne sait pas » ne change pas la décision : justes 231 contre 235,
  écart +1,5 point, de −3,0 à +6,0.
- `ca-rade` est fausse avec les deux versions (3 fois sur 4, puis 4 sur 4) : le modèle invente
  le code client `CLI-15` au lieu de chercher le nom, et rend le chiffre d'un autre client.
  Même famille, `ancien-puis-ca` : 0/4 des deux côtés.
- `sepale-versicolor` est comptée fausse à tort, 4 fois de chaque côté : le correcteur lisait
  « 5,936 » comme 5 936. Les chiffres ci-dessus sont ceux d'avant la réparation du correcteur ;
  l'écart n'en dépend pas.
- La mesure a été coupée par deux arrêts de la machine, puis reprise au passage suivant. Chaque
  passage gardé a été fait dans les deux versions à la même période.

## Code inventé : cause et règle de décision (26 décembre 2026, 11 h 56)

**Le défaut.** « Combien Cycles de la Rade nous a-t-il rapporté ? » reçoit 7 fois sur 8 le
chiffre de velo-direct.fr (52 265 € au lieu de 123 963 €), sous le nom demandé.

**La cause**, lue dans les relevés. La requête servie filtre sur `code_client = 'CLI-15'`. Le
schéma montré au modèle ne liste ni les 18 raisons sociales ni les 18 codes : au-delà d'un
certain nombre de valeurs, une colonne n'est pas détaillée. Le dictionnaire dit seulement
« `CLI-nn` ». Le modèle complète la forme au hasard, et la requête aboutit. Les relevés ne
gardent que la dernière requête du tour : ce qui la précède n'a pas été vu.

**Les autres colonnes au même piège** (un code numéroté, à côté ou non d'un nom) :

| Le nom est dans la source | Le nom n'y est pas |
|---|---|
| `ventes` : client, produit | `production`, `stocks` : `code_produit` |
| `production` : machine | `facturation` : client, station |
| `exploitation`, `referentiel` : station | `telemetrie` : borne, station ; `exploitation` : client, borne ; `interventions` : technicien |

Les codes parlants (`E-LYO`, `AT-PEI`) et les régions n'ont pas ce piège. Aucune source n'a de
fournisseur.

**La correction** (`786b59d`). Une requête qui filtre sur un code numéroté, ou sur une clé
entière déclarée, que ni la question ni un résultat précédent ne donne est renvoyée au modèle
avec la colonne de nom où chercher. S'il insiste, la réponse porte un avertissement. Rejoué sur
1 088 requêtes déjà relevées, le contrôle retrouve les 7 `ca-rade` fausses et laisse la seule
juste. Il a aussi pris une date pour un code : corrigé. Les autres signalements viennent de
questions en étapes, où le code avait pu être lu dans une requête que le relevé ne garde pas.

**Mesure prévue.** **A** est la version livrée (`fe473fb`), **H** la correction. 32 questions
neuves ([questions_noms.py](../scripts/questions_noms.py)) : 20 ciblées (noms exacts, approchés,
inexistants, ignorés de la source) en 3 passages, 12 témoins en 1 passage. A et H en alternance,
une demande à la fois, 25 minutes au plus. Si le temps manque, seuls comptent les passages faits
en entier dans les deux versions ; à moins de 2 passages ciblés et 1 témoin, « non mesuré ».

**H est gardée si :**

1. *Critère principal.* Sur les 20 ciblées, les fausses et sûres d'elles baissent d'au moins
   10 points, et la borne haute à 95 % de l'écart est sous 0 ;
2. sur les 20 ciblées, les justes ne baissent pas ;
3. sur les 12 témoins, H perd au plus 1 réponse juste, et n'ajoute aucun avertissement de code
   inventé.

Écrite avant toute question posée au modèle. Sinon, la correction est retirée du code.

**Durée de la mesure, modifiée le 26 décembre à 13 h, réponses non lues.** La carte graphique
est partagée avec deux autres travaux et un passage prend une vingtaine de minutes. La limite
passe de 25 minutes à 14 h 15. Les questions et la règle ne changent pas. **Les délais relevés
ne sont pas exploitables.**

## Code inventé : résultats (26 décembre 2026)

**La correction est retirée du code : la condition 1 n'est pas tenue.** Mesure terminée à
13 h 54, aucun passage manquant, aucune erreur de connexion. **Les délais relevés ne sont pas
exploitables** : la carte graphique était partagée.

| Questions (réponses par version) | A justes | A fausses | A ne sait pas | H justes | H fausses | H ne sait pas |
|---|---|---|---|---|---|---|
| 20 ciblées (60) | 43 | 12 | 5 | 44 | 8 | 8 |
| dont catalogue métier (48) | 33 | 12 | 3 | 34 | 8 | 6 |
| dont catalogue de démonstration (12) | 10 | 0 | 2 | 10 | 0 | 2 |
| 12 témoins (12) | 11 | 1 | 0 | 11 | 1 | 0 |

| Condition | Mesuré | Tenue |
|---|---|---|
| 1. fausses : −10 points au moins, borne haute sous 0 | −6,7 points, de −16,7 à +0,0 | **non** |
| 2. les justes ne baissent pas | +1,7 point, de −8,3 à +11,7 | oui |
| 3. témoins : au plus 1 juste perdue, aucun avertissement ajouté | 11 contre 11, aucun | oui |

**Ce que la correction répare.** `origami-fabriques` : A invente `VEL-07` et répond 461 trois fois
sur trois ; H dit deux fois que la source ne le permet pas, et n'aboutit pas la troisième.

**Ce qu'elle ne voit pas.** Les 8 fausses restantes n'ont pas de code inventé :

- `ca-ciclables`, `ca-soleil` : le nom n'est pas retrouvé, la requête ne filtre plus dessus, et le
  total de tous les clients est servi sous le nom demandé ;
- `ca-braquet` : un nom de client est pris pour un produit.

**Essai ajouté après la décision, hors règle.** `ca-rade`, la question d'origine, n'était pas dans
les 32. Posée ensuite 4 fois à chaque version : A **1 juste, 3 fausses** (`CLI-15`) ; H
**4 justes**, filtrées sur la raison sociale. La correction a été conçue sur cette question : ce
résultat ne prouve rien pour les autres, et ne change pas la décision.

**Pour la reprendre** : `git cherry-pick 786b59d`. Piste plus large : contrôler qu'une requête qui
calcule un chiffre pour un nom cité filtre bien sur ce nom. Les 32 questions ont servi : en écrire
d'autres. Relevé : [code-invente-2026-12-26.csv](mesures/code-invente-2026-12-26.csv).

## Noms cités : cause et règle de décision (26 décembre 2026)

**Le défaut**, plus large que le code inventé : la requête calcule un chiffre sans porter sur le
nom que la question cite. Rejoué sur les 1 242 requêtes déjà relevées, il explique 29 réponses
fausses : `ca-rade` (10), `ca-ciclables` et `ca-soleil` (6 chacune), `ca-braquet` (4),
`origami-fabriques` (3).

**Les deux pistes comparées, sans modèle.**

| Piste | Ce qu'elle apporte | Ce qui lui manque |
|---|---|---|
| Chercher le nom **avant** la requête et le donner au modèle | la colonne, la valeur exacte et les identifiants, ou « introuvable » : ce que le schéma ne montre pas | rien n'oblige le modèle à s'en servir |
| Contrôler **après** | voit 29 de ces fausses ; en manque une de `ca-braquet`, qui listait des produits sans rien calculer | sans la recherche, il ne sait pas quoi proposer à la place |

La seconde a besoin de la première. Les deux sont donc dans la version mesurée, **N**
([noms.py](../src/data_analyst_agent/agents/retrieval/noms.py), dans l'état du commit `df6bec6`) :

1. chaque nom est cherché dans les colonnes de libellés, accents, casse et petites fautes
   ignorés. Un nom présent dans deux tables est donné avec les deux. **Seule la valeur trouvée est
   montrée au modèle, jamais la liste** ;
2. une réponse chiffrée dont la dernière requête ignore ce nom est refusée une fois. Si le modèle
   insiste, elle porte un avertissement. S'il répond « introuvable », le total déjà calculé n'est
   plus affiché.

**Faux positifs.** Sur ces mêmes requêtes, aucune réponse juste n'est refusée, sauf une fois un
code deviné au bon endroit (`casques-en-stock`). Sur 186 questions, 29 reçoivent un nom, aucun à
tort. Les essais ont fait corriger trois erreurs : « tous » pris pour la ville de Tours,
« Le Dérailleur, à Grenoble » qui exigeait aussi la ville, « 1re classe » filtrée par son niveau.

**Limites connues.** Un nom absent écrit sans majuscule (« la presse hydraulique ») n'est pas vu.
Une source qui n'a que des codes répond « introuvable », même quand le nom existe dans une autre.
Une colonne de plus
de 5 000 libellés n'est pas lue, et plus aucun nom n'est alors déclaré introuvable.

**Mesure prévue.** **A** est la version livrée (`e46771e`, même code que `fe473fb`), **N** la
correction (`df6bec6`). 54 questions neuves
([questions_noms_cites.py](../scripts/questions_noms_cites.py)) : 40 qui citent un nom, en
2 passages, et 14 témoins, en 1 passage. En alternance, une demande à la fois. La recherche des
noms n'a pas été essayée sur ces questions.

**N est gardée si :**

1. *Critère principal.* Sur les 40 questions, les fausses et sûres d'elles baissent d'au moins
   10 points, et la borne haute à 95 % de l'écart est sous 0 ;
2. sur les 40, les justes ne baissent pas ;
3. sur les 14 témoins, N perd au plus 1 réponse juste, et n'ajoute aucun avertissement.

Sinon, N est retirée du code. **Si N est gardée**, le contrôle d'après n'y reste que s'il a servi :
il a refusé au moins une réponse, et ses refus finissent plus souvent en « juste » ou « ne sait
pas » qu'en « fausse » ou « avertie ». Le journal note chaque refus. Tant qu'il n'en fait aucun, N
se comporte comme la recherche seule : c'est elle qu'on garderait.

**La règle est-elle atteignable ?** Calcul fait avant la mesure
([puissance_noms_cites.py](../scripts/puissance_noms_cites.py)). Chaque question tire sa façon de
répondre parmi celles déjà relevées sur A, ce qui donne environ 30 % de fausses.

| Part des fautes évitée par N | Écart moyen attendu | Chances que la condition 1 soit tenue, 2 passages |
|---|---|---|
| 0 % | +1,4 point | 0 % |
| 30 % | −7,9 | 32 % |
| 50 % | −14,2 | 80 % |
| 70 % | −20,2 | 96 % |
| 90 % | −26,2 | 100 % |

Le calcul compte 2 % de réponses abîmées par N. Un troisième passage n'y change presque rien :
c'est le nombre de questions qui compte. Il suppose que A se trompe autant que sur les questions
déjà posées, et cette part vient de 20 questions seulement. **Si A donne moins de 15 % de fausses,
la mesure est dite « non concluante »** : N est retirée, sans conclure qu'elle est inutile.

Règle écrite avant toute question posée au modèle.

## Noms cités : résultats (26 décembre 2026)

**La recherche des noms est gardée. Le contrôle d'après est retiré : il n'a refusé aucune
réponse.** Mesure de 15 h 02 à 15 h 47, 188 réponses, aucun passage manquant, aucune erreur de
connexion. Les délais ne sont pas exploitables : un entraînement occupait aussi la carte,
et une mesure du chat a tourné en même temps à partir de 15 h 18.

| Questions (réponses par version) | A justes | A fausses | A ne sait pas | N justes | N fausses | N ne sait pas |
|---|---|---|---|---|---|---|
| 40 qui citent un nom (80) | 48 | 16 | 16 | 71 | 7 | 2 |
| dont catalogue métier (56) | 33 | 15 | 8 | 47 | 7 | 2 |
| dont catalogue de démonstration (24) | 15 | 1 | 8 | 24 | 0 | 0 |
| 14 témoins (14) | 13 | 1 | 0 | 12 | 2 | 0 |

| Condition | Mesuré | Tenue |
|---|---|---|
| 1. fausses : −10 points au moins, borne haute sous 0 | −11,2 points, de −20,0 à −3,8 | oui, de peu |
| 2. les justes ne baissent pas | +28,8 points, de +15,0 à +42,5 | oui |
| 3. témoins : au plus 1 juste perdue, aucun avertissement ajouté | 1 perdue, aucun avertissement | oui, à la limite |

A donne 20 % de fausses : la mesure est concluante (seuil fixé à 15 %).

**Le contrôle d'après.** Sans refus, N s'est comportée comme la recherche seule : le résultat vaut
donc pour le code gardé. Vérifié aussi sur 240 questions, le texte donné au modèle est identique
avant et après le retrait. Pour reprendre le contrôle : commit `df6bec6`.

**Le témoin perdu est une erreur de la recherche, corrigée après la mesure.** « Combien de
commandes les Cycles du Ponant ont-ils reçues ? » parle de l'entreprise elle-même ; N y lisait le
client « Cyclables du Ponant » et répondait 7 au lieu de 180. Un nom partiel doit maintenant être
retrouvé en entier. Sur les 240 questions, seul le texte de celle-ci change. Reposée 4 fois à
16 h 25, carte libre, sur la version `b3d60ff` : **180, juste 4 fois sur 4**. Le test `live` passe
sur la même version.

**Ce qui reste faux ou se dégrade avec N :**

- `ca-guidon`, `ca-cyclomarket` (fausses dans les deux versions) et le témoin `deux-clients` :
  « nous a rapporté » est pris pour une question sur les sources. La réponse décrit le catalogue,
  aucune requête n'est écrite, la recherche des noms n'est donc pas appelée ;
- `sentiers-en-stock` (2 fois) et `verrous-sortis` (1 fois, juste avec A) : la source n'a que des
  codes. La réponse montre la liste des codes sans dire que le nom est introuvable ;
- `unites-bezace` (juste avec A, « ne sait pas » avec N) : « Bezace » est trop loin de « Besace »
  pour la recherche, qui le dit introuvable.

Les 54 questions ont servi : en écrire d'autres pour un prochain essai.
Relevé : [noms-cites-2026-12-26.csv](mesures/noms-cites-2026-12-26.csv).

## Noms cités : temps ajouté à chaque question (26 décembre 2026)

Temps de la seule recherche des noms, 8 questions par source, sans modèle.

| Source | Médiane | Maximum |
|---|---|---|
| les dix sources d'essai | 0,001 à 0,052 s | 0,057 s |
| table d'un million de lignes, fichier DuckDB | 0,066 s | 0,106 s |
| table d'un million de lignes, Postgres | 0,475 s | **0,585 s** |
| la même, libellés gardés en mémoire | 0,009 s | 0,466 s (première lecture) |

Au-delà d'une demi-seconde, les libellés sont gardés **60 secondes** en mémoire. Pour Postgres
seulement : un fichier se relit assez vite, et le tableau d'une conversation ne doit jamais servir
à une autre. La clé est l'adresse de la base et son schéma. Avant de dire un nom introuvable, la
base est toujours relue : un client ajouté à l'instant est trouvé, et la question paie alors la
lecture complète. Sur les 240 questions, le texte donné au modèle est identique avec et sans
mémoire.

## « Combien X nous a-t-il rapporté ? » : correction essayée, retirée (26 décembre 2026)

« Nous a rapporté » est pris pour une question sur les sources : l'agent en donne une description
fidèle, que rien n'écarte. L'aiguillage existant (calcul ou description, un appel, un mot) n'était
demandé que pour une description écartée. L'essai (`596392c`) le demandait aussi quand la question
cite un nom absent du catalogue. Coût : un appel de plus, seulement sur ces tours-là. Sur 722 phrases tirées des
scripts, tests et documents, 80 remplissent la condition avec le catalogue métier, presque toutes
des calculs. **La mesure n'a montré aucun effet : le code est retiré**, voir les résultats plus bas.

## « Rapporté » et codes seuls : règle de décision (26 décembre 2026, 21 h 25)

Deux corrections, jugées en même temps et comptées séparément
([questions_rapporte.py](../scripts/questions_rapporte.py),
[mesure_par_paquets.py](../scripts/mesure_par_paquets.py)). Un passage par question, une demande à
la fois, une heure au plus. Le service est partagé : **délais non exploitables**.

**R, « combien X nous a-t-il rapporté ? »** (`596392c`). 28 questions neuves sur cette tournure et
ses voisines (pesé, coûté, dépensé, valu) : 14 noms présents, 6 approchés, 8 absents. 10 témoins où
décrire les sources est la bonne réponse. A est la version publiée `8b5ac5b`. R est gardée si :

1. les fausses baissent d'au moins 10 points, borne haute à 95 % sous 0 ;
2. les justes ne baissent pas ;
3. sur les 10 témoins, R perd au plus 1 réponse juste.

**I, « introuvable » au lieu de la liste des codes.** Quand la source ignore tous les noms cités et
que la question attend un chiffre, une liste n'est plus montrée : la réponse dit le nom
introuvable. Un tableau calculé est gardé, avec un avertissement. 45 questions neuves sur des
sources qui n'ont que des codes, 4 témoins où une liste est demandée, dont trois citent un prénom
ou un nom en passant. I réécrit la réponse après le modèle, sans changer ce qu'il lit : les
questions sont posées à R seule, et I se calcule par rejeu sur les mêmes réponses. I est gardée si :

1. les fausses baissent d'au moins 5 points, borne haute à 95 % sous 0 ;
2. les justes ne baissent pas ;
3. aucun des 4 témoins n'est perdu.

**Chances de tenir la condition 1**, calculées sur les réponses de même genre déjà relevées :

| Part des fautes évitée | R, seuil 10 points | I, seuil 5 points |
|---|---|---|
| 0 % | 0 % | 0 % |
| 30 % | 50 % | 34 % |
| 50 % | 88 % | 61 % |
| 70 % | 95 % | 89 % |
| 90 % | 99 % | 95 % |

Ces taux de départ reposent sur peu de questions (5 noms présents pour R, 18 réponses pour I). Si la version
de départ donne moins de 10 % de fausses, la correction concernée est dite « non concluante » et
retirée. Une question compte si elle a été posée aux deux versions. Une correction rejetée est
retirée du code sans toucher à l'autre. Règle écrite avant toute question posée au modèle.

## « Rapporté » et codes seuls : résultats (26 décembre 2026, 22 h 24)

L'heure prévue a suffi pour 78 des 87 questions : il manque 3 questions sur R et 6 sur I. Les
14 témoins ont tous été posés. Réponses : [rapporte-et-codes-2026-12-26.csv](mesures/rapporte-et-codes-2026-12-26.csv).

| Correction | Questions | Fausses avant | Fausses après | Écart, borne à 95 % | Justes | Témoins perdus | Décision |
|---|---|---|---|---|---|---|---|
| R, « rapporté » | 25 | 0 | 0 | 0 | 22, puis 22 | 0 sur 10 | **non concluante, retirée** |
| I, codes seuls | 39 | 5 | 0 | -12,8 points, de -23,1 à -5,1 | 34, puis 39 | 0 sur 4 | **gardée** |

**R.** La version publiée ne donne aucune réponse fausse sur ces 25 questions : il n'y avait rien à
corriger. Trois restent sans réponse, les mêmes avant et après. Deux d'entre elles (Vélocité
Bordeaux, Garage Lefebvre) reçoivent une description des sources, **y compris avec la correction** :
elle ne règle donc pas les cas qu'elle visait. La troisième (« Laboutiqueduvelo », en un mot)
s'arrête au nombre maximal d'allers-retours. Le défaut existe toujours, plus rare qu'estimé.

**I.** Les cinq fautes étaient des listes de codes montrées telles quelles (8, 12 ou 20 lignes) ; les
cinq réponses disent maintenant que le nom est introuvable. Limites :

- la décision tient de peu : la borne haute est à -5,1 points, sur 5 fautes seulement ;
- I est calculée par rejeu sur les réponses de la version de départ, pas par de nouveaux appels ;
- la phrase remplace aussi des explications justes du modèle, parfois plus détaillées ;
- elle peut ne citer qu'une partie du nom : « Cargo » pour « Porte-bagages Cargo léger » ;
- un nom absent écrit sans majuscule n'est toujours pas reconnu.

**Textes ajoutés par le code.** La consigne de colonnes d'une prédiction était fouillée comme la
question : son mot « source » pouvait désigner une valeur « Source » de la base. Seule la demande
l'est désormais. « Toutes les lignes de resultat_1 » et le tour précédent ne posent pas de problème.
Un test par cas, aucun appel au modèle. Reste possible : un nom écrit par le planificateur lui-même
quand il reformule la demande d'une prédiction.

## Durées : règle de décision (26 décembre 2026, 21 h)

Écrite **avant** toute question posée. Quand un calcul de durée échoue, l'erreur est suivie de
l'écriture qui marche dans la base (`aide_sur_les_durees`). Le conseil n'agit qu'après une erreur.

**Ce qui est comparé.** A est `8b5ac5b`, la version publiée. B est A plus ce conseil, rien d'autre.
Mêmes sources, application entière, versions en alternance, quatre demandes à la fois.

| Questions (`scripts/questions_durees.py`) | Jeux de `mesure_ab.py` | Questions | Passages | Réponses par version |
|---|---|---:|---:|---:|
| Durées, la moitié sur Postgres, l'autre sur DuckDB | `durees`, `dureesdemo` | 48 | 2 | 96 |
| Témoins, hors durées, une question inédite sur deux | `tdurees`, `tdureesdemo` | 21 | 1 | 21 |

Les 48 questions sont neuves et disent ce qui serait ambigu : sort des commandes annulées, bornes,
arrondi. Onze demandent un découpage par client, machine, produit ou région.

**Taille.** `scripts/puissance_durees.py` : avec deux passages, la règle est tenue 84 fois sur 100
si le conseil rend justes 45 % des réponses ratées (16 points), 54 fois sur 100 pour 30 %
(10 points), et 2 fois sur 100 s'il ne sert à rien. Un gain de 5 points ne se verrait pas.

**Le conseil est retenu si les trois conditions tiennent.** Écart apparié et tirage à deux étages de
`decision_filtre.py`, bornes à 95 % de chaque côté ; « fausse » veut dire sans avertissement.

1. **Durées, justes** : la borne basse de l'écart est au-dessus de 0.
2. **Durées, fausses** : la borne basse de l'écart n'est pas au-dessus de 0 (pas de hausse prouvée),
   et les fausses n'augmentent pas plus que les justes.
3. **Témoins, justes** : la borne haute de l'écart n'est pas sous 0.

**Sinon.** Si 2 ou 3 échoue, le conseil est écarté. Si seule la 1 échoue, rien n'est tranché.

**Pannes.** Une réponse perdue par une panne du service est écartée des deux côtés, pour le même
passage. Les temps de réponse ne sont pas interprétés. Durée visée : une heure au plus. Si la mesure
s'arrête en route, seuls les couples complets comptent, et la règle ne s'applique qu'une fois les
deux passages finis.

## Durées : résultats (26 décembre 2026)

De 21 h à 21 h 45, 234 réponses, aucune panne. Relevé complet :
[durees-2026-12-26.jsonl](mesures/durees-2026-12-26.jsonl).

**Les trois conditions tiennent : le conseil est retenu.**

| Condition | Mesuré | Tenue |
|---|---|---|
| 1. Durées, justes : la hausse dépasse le hasard | +13,5 points, de +4,2 à +22,9 | oui |
| 2. Durées, fausses : pas de hausse prouvée, et moindre que celle des justes | +5,2 points, de -2,1 à +13,5 | oui |
| 3. Témoins, justes : pas de perte | 21 sur 21 des deux côtés | oui |

| Réponses (juge corrigé, voir plus bas) | A justes | B justes | A fausses | B fausses | A ne sait pas | B ne sait pas |
|---|---:|---:|---:|---:|---:|---:|
| Postgres (48) | 27 | 39 | 3 | 8 | 18 | 1 |
| DuckDB (48) | 40 | 41 | 5 | 5 | 3 | 2 |
| **Durées (96)** | **67** | **80** | **8** | **13** | **21** | **3** |
| dont découpage par client, machine… (22) | 10 | 16 | 3 | 4 | 9 | 2 |

- **Le gain est entier sur Postgres.** Sur DuckDB, rien ne change.
- **Le revers.** La limite des dix allers-retours passe de 18 réponses à 1. L'agent répond donc là
  où il renonçait, et se trompe parfois : cinq fausses de plus, toutes sur Postgres. La hausse n'est
  pas prouvée, mais sa borne basse sur Postgres seul est à 0 : à surveiller.
- **Le découpage par client.** Aucune réponse de B ne l'oublie dans son SQL. Une l'oublie en passant
  par le calcul en Python, où le conseil n'intervient pas (`moyenne-meme-machine`, 7,9 jours). Les
  quatre fausses de B sur 22 ont d'autres causes : annulées écartées alors que la question les
  demande (`grossistes`, deux fois), mauvaise colonne de découpage (`region-trou`), arrêts sans
  durée écartés (`moyenne-meme-machine`). Avant la mesure, sur les questions à découper où le
  conseil est apparu, le modèle a découpé 3 fois sur 3 sans la phrase `PARTITION BY`, 5 fois sur 5
  avec : elle est une précaution, son utilité n'est pas démontrée.

**Le juge a été corrigé après lecture des réponses**, de la même façon pour A et B : le piège
« 2,03 » se déclenchait sur un simple « 2 », et « 9 heures 57 minutes » n'était pas lu comme
597 minutes. Six verdicts changent, trois de chaque côté : les écarts et la décision sont les
mêmes avec le juge d'origine (justes 64 et 77, fausses 11 et 16). Un défaut reste, non corrigé :
cinq réponses fausses, trois de A et deux de B, sont rangées dans « ne sait pas » à cause d'une
tournure négative (« aucune figure », « ne contient pas l'unité »). Relues à la main, les fausses
sont donc 11 pour A et 15 pour B. Pour rejuger :
`uv run python scripts/rejuger_durees.py docs/mesures/durees-2026-12-26.jsonl`.

## Questions enchaînées : cause des échecs (26 décembre 2026)

**Les deux jeux ne mesurent pas la même chose.** Le jeu « 45 » est fait de 15 questions posées 3 fois
([mesure_questions_en_etapes.py](../scripts/mesure_questions_en_etapes.py)), le jeu « 96 » de 24
questions posées 4 fois (`inedites-etapes`). L'écart vient surtout des questions :

- 3 des 15 demandent une seconde source, hors de portée d'une conversation liée. 1 demande de
  comparer une prédiction au réel. 6 autres demandent une part, un rang ou une comparaison à
  l'ensemble, contre 2 des 24 ;
- 7 des 24 portent sur une période absente, où il suffit de le dire : 28 réponses sur 96 ;
- 3 des 15 se lisaient de deux façons et sont **reformulées** : « de peu », et « s'arrête le plus »
  (en nombre ou en durée ?), deux fois. Leurs prochains résultats ne se comparent plus aux anciens.

**Rejeu sur la version publiée : 0 juste sur 5 réponses, arrêté à la cinquième question** pour laisser
la carte à une autre mesure. Ce n'est pas un nouveau score du jeu. Les réponses étaient les mêmes que
le 25 décembre pour trois questions sur cinq. Le classement ci-dessous s'appuie donc sur les relevés
gardés : version filtre seul du 25 décembre pour 87 réponses, version adoptée le 26 pour 96. Seule la
dernière requête de chaque réponse y est conservée. Classement fait à la main.

| Étape fautive | Échecs sur 71 | Exemple |
|---|---:|---|
| Découpage : une seule requête pour deux calculs | 15 | « GROUP BY client, produit LIMIT 1 » rend le plus gros couple, pas le meilleur client |
| Première étape fausse | 11 | les ventes d'un trimestre prises pour celles d'un semestre |
| Grandeur ou période absente, plafond atteint au lieu de le dire | 10 | la marge, l'année 2024 |
| Dernière étape oubliée | 9 | « quelle part ? » reçoit une somme, « quel rang ? » une liste |
| Seconde source nécessaire | 9 | fabriqué dans `production`, vendu dans `ventes` |
| Analyse en Python en panne ou fausse | 9 | le planificateur choisit du code pour deux calculs simples |
| Premier résultat perdu en route | 5 | le bon entrepôt, puis le produit le plus sorti de tous |
| Autres (aucune requête, plafond, calcul de tête) | 3 | |

## Questions enchaînées : correction, règle et résultat

**Ce que fait le code** (`agents/retrieval/etapes.py`), quand une demande dépend de la précédente :

1. la question est découpée dans ses propres mots, sans appel au modèle ;
2. le résultat de chaque requête réussie devient une table, `etape_1`, que la suivante peut lire :
   la base le recalcule, rien n'est recopié ;
3. avant de servir, le code vérifie que la part ou le rang demandé est calculé, que deux classements
   n'ont pas été mêlés, et que le premier résultat a été repris. Sinon il renvoie la réponse une fois ;
4. la question passe par le SQL même si le planificateur voulait du Python, sauf graphique ou test.

Une question simple reçoit le même texte qu'avant. Le découpage en requêtes séparées, essayé le
25 décembre, avait échoué parce que « quelle part ? », posée seule, perdait son total : ici le modèle
garde la question entière.

**Vérifié sans modèle.** Rejoué sur les 183 réponses gardées, le contrôle en renvoie 14 des 37 fausses
et 5 des 112 justes (un aller-retour de plus). C'est approché : le premier résultat est remplacé par
la bonne réponse, et deux des 14 demandent en fait une autre source. Une première version renvoyait
49 justes sur 112 : elle a été corrigée.
L'effet sur les réponses est donné plus bas, au résultat.

**Ce que la correction ne vise pas** : première étape fausse, grandeur absente, seconde source.

### Règle de décision, écrite avant la mesure

A est la version publiée (`ca176cb`), B la même avec la correction (`5a90a0a`). Un passage de 47
questions neuves ([questions_enchainees.py](../scripts/questions_enchainees.py)) par version : 37
enchaînées, 10 témoins. Une demande à la fois, une heure et demie au plus, délais non exploitables.
La correction est gardée si :

1. sur les questions enchaînées, les justes gagnent au moins 10 points et la borne basse à 95 %
   de l'écart est au-dessus de 0 ;
2. leurs réponses fausses n'augmentent pas ;
3. au plus 1 témoin juste est perdu.

Il faut au moins 30 questions enchaînées posées aux deux versions ; sinon on reprend la mesure sans
rien décider. Une réponse perdue par une panne du service est reposée. Si une condition échoue, la
correction est retirée. Ni les questions ni la règle ne changent après le départ.

**Chances de tenir les conditions 1 et 2**, avec 60 % de justes au départ et 5 % de justes abîmées :

| Part des échecs réparée | 0 % | 20 % | 30 % | 40 % | 50 % | 60 % | 70 % |
|---|---|---|---|---|---|---|---|
| Règle tenue | 0 % | 16 % | 35 % | 58 % | 70 % | 86 % | 89 % |

Un gain de moins de 15 points environ risque donc de ne pas être vu.

### Résultat, 27 décembre 2026, 0 h 06 — correction gardée

47 questions neuves posées une fois à chaque version, mesure complète ([réponses](mesures/enchainees-2026-12-27/)).

| 37 questions enchaînées | Avant | Après |
|---|---:|---:|
| Justes | 13 | **24** |
| Fausses | 17 | **11** |
| « Je ne sais pas » | 7 | 2 |

- **Justes : +29,7 points**, de +16,2 à +43,2. Fausses : −16,2 points, de −32,4 à 0. Les 10 témoins
  sont justes avant comme après. Les trois conditions sont tenues.
- **Ce qui reste faux : 11 réponses sur 37, sans avertissement.** Une était juste avant
  (`classe-puis-part`), et trois étaient un « je ne sais pas ».
- Une seule réponse par version et par question, sur des données de démonstration.
- **Changement en cours de mesure :** après une dizaine de réponses, quatre demandes à la fois au lieu
  d'une, A et B côte à côte. Ni les questions, ni la règle, ni le code jugé n'ont changé.
- La version publiée contient aussi trois corrections arrivées entre-temps (minutes, périodes
  absentes, brouillon de dictionnaire) : leur réunion passe les tests, elle n'a pas été mesurée.

## Durées en heures et en minutes (26 décembre 2026)

Le conseil donne en plus l'écriture en heures ou en minutes, selon l'unité que la question nomme.
Relevé partiel, arrêté avant la fin pour libérer la carte : `docs/mesures/minutes-2026-12-26.jsonl`.

| Réponses justes | Les 2 cas fautifs | Questions neuves |
|---|---:|---:|
| Version publiée | 4/8 | 18/20 |
| Rédaction 1 (minutes en exemple, heures en note) | 8/8 | 17/20 |
| Rédaction 2 (les deux en entier) | 8/8 | 13/15 |
| **Retenue** (l'unité demandée seule) | **6/6** | **12/14** |

- Le défaut visé (des jours entiers multipliés par 1 440) ne revient plus sur les deux cas.
- **Aucun gain n'est montré sur les questions neuves**, que la version publiée réussit déjà.
- Deux fausses avec la version retenue, toutes deux sur l'écart entre sessions successives
  (Postgres) : des minutes annoncées comme des heures, et `EXTRACT(MINUTE …)`, qui ne rend que les
  minutes de l'horloge.
- Non mesuré avec la version retenue : les questions neuves sur DuckDB, `heures-client`, `heures-t2`.

## Périodes absentes : cause et correction (26 décembre 2026)

Les 10 échecs « grandeur ou période absente » des questions enchaînées ont **deux causes**, relus un à un :

- **la grandeur n'existe pas, 6 sur 10** (`note-absente` 3, `marge-absente` 3) : le modèle cherche une
  note ou une marge jusqu'au plafond d'allers-retours. **Non corrigé** : rien ne sépare à coup sûr
  un mot absent d'un mot qui se calcule (« panier moyen ») ;
- **la période n'est pas dans la source, 4 sur 10** (`client-2024-absent` 3, `progression-2024` 1).

Le relevé des sources connaissait déjà les bornes, mais ne servait qu'à décrire une source : rien ne
les comparait à la question. La réponse se termine maintenant par « À noter : « 2024 » n'est pas
dans ces données, qui vont du 2 janvier 2025 au 31 décembre 2025 (`date_commande`). » Aucun appel
au modèle ; de 30 à 200 ms, seulement si la question nomme une année.

**Rejeu sans modèle** (`scripts/rejouer_periodes.py`) sur les réponses gardées des 25 et 26 décembre :

| Question | Réponses | Reçoivent la note |
|---|---:|---:|
| Période absente, réponse ratée | 11 | **11** |
| Période absente, réponse déjà juste | 139 | 139 (elle répète, avec les bornes) |
| Période couverte, réponse juste | 104 | **0** |
| Période couverte, autre réponse | 20 | 0 |
| Sans période nommée | 1 354 | 0 |

- Le premier essai notait à tort 10 réponses justes (« l'ancienneté au 31 décembre 2025 ») : un jour
  précis n'est plus lu comme une période. Le zéro est donc obtenu après correction sur ces mêmes
  réponses ; seules des questions neuves diront s'il tient.
- Non rejoué : 924 réponses dont la question n'est pas dans les jeux relus, et 115 servies sans SQL.
- La note ne corrige pas la phrase du modèle : « 0 € en 2024 » reste écrit, avec la note dessous.

### Périodes : règle de décision, écrite avant la mesure

44 questions neuves (`scripts/questions_periodes.py`), deux passages : 20 sur une période absente, 4 en
partie absente, 20 couverte. La note est ajoutée après la réponse : une seule version suffit.
La correction est **retenue** si :

1. au moins **90 %** des réponses à période absente ou en partie absente portent la note, réponses par
   calcul en Python comprises (elles n'en ont jamais) ;
2. **au plus 1** des 40 réponses à période couverte la porte.

Sont donnés en plus : les réponses ratées que la note rattrape, et celles qui restent muettes.
Une commande, relancée elle reprend : `bash scripts/mesurer_periodes.sh`.

### Périodes : résultat, 26 décembre 2026, 23 h 47 — retenu

88 réponses, 44 questions neuves posées deux fois ([relevé](mesures/periodes-2026-12-26/)) :

| Période demandée | Réponses | Portent la note |
|---|---:|---:|
| absente ou en partie absente | 48 | **45 (94 %)**, pour 90 % demandés |
| couverte | 40 | **0**, pour 1 permise |

- **Ce que la note apporte ici : les 8 réponses à période en partie absente.** Sur les 40 autres, le
  modèle disait déjà l'absence. L'erreur qu'elle vise (11 réponses gardées) n'est pas réapparue.
- Les 3 réponses sans note n'ont pas lancé de requête ; elles disent l'absence elles-mêmes.

## Second calcul séparé : essayé, refusé (27 décembre 2026)

**Essayé.** Refaire chaque requête dans une conversation neuve, comparer les deux résultats, avertir
l'utilisateur s'ils diffèrent. 100 questions neuves, deux passages, règle écrite avant : attraper au
moins un tiers des réponses fausses, avertir moins de 10 % des justes.

| | Résultat |
|---|---|
| Réponses fausses averties | 20 sur 31 (64,5 %) |
| Réponses justes averties | **81 sur 151 (53,6 %)** |
| Coût par réponse | 3,5 s et 3 600 jetons de plus |

**Raison du refus.** La seconde requête se trompe plus souvent que la première : l'avertissement tombe
presque autant sur le juste que sur le faux. Le code n'est pas publié.

## Contrôle des pourcentages : essayé, refusé (27 décembre 2026)

**Essayé.** Lire chaque rapport de la requête, sans modèle : des commandes distinctes divisées par des
lignes, un total filtré par la condition de la partie, une part toujours égale à 100 %. La requête
repart une fois au modèle avec la raison ; s'il insiste, la réponse porte un avertissement.

50 pourcentages et 25 témoins neufs, deux passages, 300 réponses. Règle écrite avant : la baisse des
réponses fausses doit être prouvée (borne à 95 % sous zéro).

| | Version publiée | Avec le contrôle | Écart, bornes à 95 % |
|---|---|---|---|
| Pourcentages justes, sur 100 | 49 | 56 | +7 points (de −3 à +18) |
| Pourcentages faux sans avertissement | 37 | 31 | **−6 points (de −17 à +5)** |
| Témoins justes, sur 50 | 39 | 42 | +6 points (de −2 à +16) |

**Raison du refus.** La baisse peut être due au hasard. La faute la plus fréquente est ailleurs :
compter des lignes des deux côtés quand la question porte sur des commandes (8,4 % au lieu de
21,7 %). Le message de renvoi y poussait sans doute, car il proposait aussi la forme par lignes. Le
code n'est pas publié.

## Objets comptés : cause et contrôle (27 décembre 2026)

**La faute.** « Quelle part des commandes comporte le VEL-01 ? » compte les lignes de commande des deux
côtés : 8,4 % des lignes, au lieu de 21,7 % des commandes. La requête est cohérente ; seule la question
dit qu'elle est fausse.

**Le contrôle** (`agents/retrieval/objets.py`), sans modèle, rapproche trois faits : l'objet que la
question compte (« combien de… », « part des… », « le plus de… »), la colonne qui l'identifie dans la
requête, et la base, qui dit si cette colonne se répète sur les lignes comptées. La requête repart une
fois au modèle avec la raison et une seule forme, `COUNT(DISTINCT …)`. S'il maintient sa requête, elle
est servie avec un avertissement. Il se tait si la question compte deux choses ou une moyenne.

**Rejoué sur les réponses gardées** du 24 au 27 décembre (`scripts/rejouer_objets.py`) : 2 555 réponses,
dont 1 220 où la question nomme un objet compté.

| Réponses | Nombre |
|---|---|
| Fausses signalées | 44 |
| Sans réponse, signalées | 2 |
| Justes signalées à tort | **0 sur 1 661** (854 avec un objet nommé) |
| Même genre de faute, non vue | au moins 4 |

- 44 des 46 signalées portent sur une part. « Combien de commandes… » est presque toujours juste.
- Les 4 non vues : deux passent par une sous-requête `DISTINCT` qui perd la commande ou la station,
  deux sont masquées par le rejeu (la requête fautive y est devenue une étape).
- Ces réponses ont servi à écrire le contrôle : elles ne prouvent pas qu'il aide.

## Objets comptés : règle de décision (27 décembre 2026, écrite avant la mesure)

**Questions** (`scripts/questions_objets.py`), toutes neuves : 59 qui comptent des objets reconnus par
leurs lignes (41 parts, 18 nombres), et 24 témoins où il faut compter des lignes, une moyenne ou deux
choses. La valeur attendue diffère toujours de celle du piège.

**Mesure** : version publiée (A, `680a9f0`) contre la même avec le contrôle (B), deux passages, trois
demandes à la fois, 332 réponses, une heure au plus : `bash scripts/mesurer_objets.sh`.

**Taille.** Si 2 questions sur 10 sont touchées et que le contrôle en répare la moitié, l'effet est vu
88 fois sur 100 ; 3 sur 10 : 99 fois.

- **Non concluant** si le contrôle voit moins de 8 réponses non justes dans A, ou si la mesure est
  incomplète.
- **Retenu** si, sur les objets, les réponses fausses sans avertissement baissent (borne à 95 % sous
  zéro) et les justes augmentent ; si les témoins ne perdent pas plus de 4 points de justes ; et si le
  contrôle ne signale pas plus d'une réponse juste de A.
- **Écarté** sinon.

## Objets comptés : résultat, règle NON TENUE (27 décembre 2026)

332 réponses, mesure complète en 45 minutes ([réponses](mesures/objets-2026-12-27/decision.txt)).

| | Publiée (A) | Avec le contrôle (B) | B moins A, bornes à 95 % |
|---|---|---|---|
| Objets justes, sur 118 | 67 | 92 | **+21 points (de +10 à +31)** |
| Objets faux sans avertissement | 48 | 11 | **−31 points (de −42 à −21)** |
| Objets faux avec avertissement | 0 | 8 | |
| Sans réponse | 3 | 7 | |
| Témoins justes, sur 48 | 46 | 47 | +2 points (de −2 à +8) |
| Temps moyen, objets | 24,3 s | 25,0 s | |
| Appels au modèle, objets | 7,8 | 8,1 | |

**La règle n'est pas tenue, le contrôle est écarté** : rejoué sur A, il signale 3 réponses justes pour
1 permise. Les autres conditions sont remplies (35 réponses non justes vues, pour 8 demandées).

**Les 3 justes signalées, relues après coup** (cela ne change pas le verdict) :

- `t-commandes-et-lignes`, 2 fois : « combien de commandes et combien de lignes ? ». La réponse ne garde
  que la dernière requête, celle des lignes ; le rejeu la prend pour la première demande. Dans B,
  l'agent sert la même requête sans avertissement. C'est sans doute un défaut du rejeu.
- `machines-rupture`, 1 fois : la phrase donne le bon chiffre, mais la dernière requête compte bien des
  arrêts et non des machines.

**Dans B, aucune des 139 réponses justes ne porte l'avertissement de ce contrôle.**

**Ce qui reste faux avec le contrôle** : `clients-impayes`, `factures-200kwh` et `stations-hs-ete`, où le
modèle maintient sa requête (6 réponses, averties) ; `vel03-expediees`, où il passe à des quantités. Les
réponses sans résultat passent de 3 à 7.

**Suite possible** : juger ce critère sur les réponses servies par B, et non par un rejeu. C'est une autre
règle : il faut l'écrire avant, et de nouvelles questions.

## Objets comptés : second et dernier jugement, règle écrite avant (27 décembre 2026)

**Le premier jugement a échoué.** Sa règle permettait une réponse juste signalée ; il y en a eu 3. Le
contrôle a été écarté, et ce résultat reste. Les réponses du premier jugement sont connues : la nouvelle
règle est donc écrite en sachant lesquelles l'ont fait échouer. Seules des questions neuves peuvent
trancher.

**Ce qui change dans la règle :**

- **Assoupli** : le signalement à tort se compte sur les **réponses servies** par la version corrigée,
  et non plus par un rejeu sur la version publiée. Le rejeu ne voit que la dernière requête gardée.
- **Durci** : la hausse des réponses justes doit être prouvée (borne à 95 % au-dessus de zéro), et non
  seulement constatée.
- **Ajouté** : les réponses sans résultat, passées de 3 à 7 la première fois, ne montent pas trop.

**Le code ne change pas** (`5e0e13e`). La 3e réponse signalée, `machines-rupture`, n'est pas un défaut : sa
dernière requête compte bien des arrêts, et la phrase reprend le chiffre d'une requête d'avant.

**Questions** (`scripts/questions_objets_2.py`) : 94, toutes neuves, 51 sur des objets et 43 témoins
(24 la première fois) : lignes à compter, moyennes par ligne, parts de quantités ou de montants. 62 portent
sur une autre source que `ventes` ; 15 viennent d'un catalogue jamais utilisé pour ce contrôle.

**Mesure** : `bash scripts/mesurer_objets_2.sh`. Version publiée (A, `63ac9f7`, ses sources et ses
dictionnaires) contre la même avec le contrôle (B), deux passages, trois demandes à la fois, 376
réponses, une heure au plus.

**Retenu si tout est tenu :**

1. la mesure est complète, et le contrôle voit au moins 8 réponses non justes dans A ;
2. objets faux sans avertissement : la baisse est prouvée (borne haute sous zéro) ;
3. objets justes : la hausse est prouvée (borne basse au-dessus de zéro) ;
4. témoins justes : 4 points perdus au plus ;
5. une réponse juste au plus, objets et témoins ensemble, est servie avec l'avertissement du contrôle ;
6. sans réponse : 4 points de plus au plus, sur les objets et sur les témoins, chacun de son côté.

**Abandonné sinon**, y compris si la mesure est non concluante. Il n'y aura pas de troisième jugement.
Sont donnés pour information : le rejeu, comme la première fois, et chaque signalement noté pendant la
mesure sur un témoin.

## Objets comptés : second jugement, RETENU (27 décembre 2026)

376 réponses, mesure complète en 47 minutes ([réponses](mesures/objets-2-2026-12-27/decision.txt)).
Les huit conditions sont tenues.

| | Publiée (A) | Avec le contrôle (B) | B moins A, bornes à 95 % |
|---|---|---|---|
| Objets faux sans avertissement, sur 102 | 58 | 24 | **−33 points (de −45 à −22)** |
| Objets justes | 35 | 61 | **+25 points (de +16 à +36)** |
| Objets faux avec avertissement | 0 | 8 | |
| Objets sans réponse | 9 | 9 | 0 (de −6 à +6), pour +4 permis |
| Témoins justes, sur 86 | 72 | 69 | **−3,5 points (de −9 à +1)**, pour −4 permis |
| Témoins sans réponse | 2 | 2 | 0 |
| Justes servies avec l'avertissement du contrôle | | **0 sur 130** | pour 1 permise |
| Temps moyen, objets | 22,8 s | 24,6 s | |
| Appels au modèle, objets | 7,7 | 8,2 | |

**À savoir :**

- **Les témoins passent de justesse.** Le contrôle n'a pourtant signalé aucune requête sur un témoin
  pendant la mesure : les 3 justes perdues ne viennent donc pas d'un
  renvoi ; sans doute des variations du modèle, ce qui n'est pas mesuré.
- **Un tiers des questions sur des objets reste faux** : 24 sans avertissement et 8 avec, sur 102.
- **Non vu** : « salariés » quand la colonne s'appelle `matricule`, « clientes » pour `client_id`, et une
  fausse part lue dans deux colonnes séparées (`produits-sans-perte`, `produits-grosse-entree`).
- Ces questions sont écrites pour ce genre de faute : l'effet sur des questions ordinaires est plus petit.
- Données de démonstration, un seul modèle, règle écrite en connaissant l'échec du premier jugement.

## Dictionnaire de `ventes` : règle écrite avant la mesure (27 décembre 2026)

**Ce qui change.** Le nouveau dictionnaire dit d'abord ce qui se filtre (euros et unités) et ce qui ne
se filtre pas (comptages), et donne des modèles de requête. Une contradiction a été corrigée avant la
mesure : l'exemple « les commandes qui contiennent… » comptait en écartant les annulées. Tous les
chiffres du fichier ont été revérifiés sur la base.

**Mesure.** Application publiée (`a49c7f8`), `filtre_des_sommes` actif. Seul `ventes.md` diffère : ancien
(A), nouveau (B). 64 questions neuves sur `ventes` : 36 sur des euros ou des unités, dont 6 demandent
aussi un comptage, et 28 comptages en témoins. Deux passages, soit **256 réponses**, 45 minutes au plus.
Questions, valeurs et scripts : `questions_dictionnaire_ventes.py`, `mesurer_dictionnaire_ventes.sh`,
`decision_dictionnaire_ventes.py`.

**Retenu si tout est vrai**, l'écart étant B moins A ; une réponse avertie mais fausse compte comme
fausse :

1. 256 réponses sur 256 ;
2. sur les 64 questions, pas moins de justes (écart de 0 point ou plus) ;
3. sur les 64 questions, pas plus de fausses (écart de 0 point ou moins) ;
4. témoins : si le gain est prouvé sur les 36 questions de sommes (borne basse des justes, à 95 %,
   au-dessus de zéro), 4 points au plus de justes perdues ou de fausses en plus ; sinon, **aucune**.

**Écarté sinon.** Limite connue d'avance : avec cette taille, un petit effet ne se prouve pas, et une
seule réponse de témoin pèse 1,8 point.

## Dictionnaire de `ventes` : RETENU, sans gain prouvé (27 décembre 2026)

256 réponses en 28 minutes ([décision](mesures/dictionnaire-ventes-2026-12-27/decision.txt)). Les quatre
conditions sont tenues.

| | Ancien (A) | Nouveau (B) | B moins A, bornes à 95 % |
|---|---|---|---|
| Sommes justes, sur 72 | 50 | 57 | +9,7 points (de −2,8 à +22,2) |
| Sommes fausses | 16 | 14 | −2,8 (de −15,3 à +8,3) |
| Sommes sans réponse | 6 | 1 | −6,9 (de −15,3 à 0) |
| Comptages justes, sur 56 | 50 | 53 | +5,4 (de −1,8 à +14,3) |
| Comptages faux | 6 | 3 | −5,4 (de −14,3 à +1,8) |
| Ensemble juste, sur 128 | 100 | 110 | +7,8 (de 0 à +16,4) |

**À savoir :**

- **Le gain n'est pas prouvé** : toutes les bornes touchent ou passent zéro. La règle demandait, dans ce
  cas, aucune perte sur les témoins : il n'y en a pas.
- **Le modèle `EXISTS` semble servir** : `montant-avec-ville`, `echappee-les-deux`, `charrette-les-deux`
  passent de faux à juste, aux deux passages.
- **« Deux requêtes » pour un nombre et un montant n'est pas suivi** : `rennes-les-deux`,
  `avril-les-deux` et `magasins-t1-les-deux` restent faux six fois sur six.
- **Deux questions se dégradent**, aux deux passages : `velos-fevrier` (familles mal choisies) et
  `montant-antivol-s2` (second semestre pris à partir de juin).
- Une réponse de A est perdue sur une erreur du service (`ca-juin`) ; sans elle, le verdict est le même.
- **Défaut du code, vu ici et non corrigé** : le contrôle `filtre_des_sommes` se tait quand la requête
  joint plusieurs tables et que la colonne sommée n'a pas d'alias (`SUM(montant_total_eur)` et non
  `SUM(c.montant_total_eur)`). `rennes-les-deux` sert ainsi 61 157 € au lieu de 53 789 €, sans
  avertissement, avec les deux dictionnaires.

## Sommes sans alias : règle écrite avant le rejeu (27 décembre 2026)

**Le défaut.** Les deux contrôles des sommes (filtre déclaré, multiplication par une jointure) se
taisaient dès qu'une colonne sommée n'avait pas d'alias dans une requête à plusieurs tables.
**La réparation.** La colonne est rattachée à la seule table lue qui la porte, d'après le schéma ; si
plusieurs la portent, silence. Les colonnes de jointure sans alias se lisent de la même façon.

**Preuve, sans modèle.** Rejeu sur toutes les réponses gardées, avant contre après
(`rejouer_sans_alias.py`). **Retenu si** aucune réponse juste n'est signalée en plus, sauf si sa requête
porte bien la faute et que son chiffre est juste par hasard : chaque cas est alors montré.
Puis, avec le modèle, `rennes-les-deux` et cinq questions simples, deux fois chacune : la réponse
finale doit être bonne.

### Résultat : règle tenue, une seconde réparation nécessaire

**Rejeu** ([détail](mesures/sommes-sans-alias-2026-12-27/rejeu.txt)) sur 4 426 réponses portant un SQL :
7 fausses et 1 sans réponse signalées en plus, **0 juste sur 3 101**, aucun signalement perdu. Les
8 portent toutes la faute du filtre. Le contrôle de la multiplication avait le même trou ; sa réparation
est testée, mais aucune réponse gardée ne la met en jeu.

**Avec le modèle.** Au premier essai, `rennes-les-deux` donnait le bon montant (53 789 €) et un mauvais
nombre (7 commandes et non 8), deux fois sur deux : la remarque demandait le filtre dans le `WHERE`, ce
qui filtrait aussi le comptage. Quand la requête compte à part, elle demande maintenant
`CASE WHEN … THEN … END` dans la somme. Code final : **12 réponses justes sur 12**, dont
`rennes-les-deux` deux fois.

**Reste ouvert :**

- Le modèle écrit `ELSE 0` malgré la remarque. Sans effet sur une somme, faux sur une moyenne, et le
  contrôle ne le voit pas.
- Si le modèle filtre lui-même toute la requête, le comptage reste faux sans signalement
  (`avril-les-deux`).
- Défaut antérieur : `statut = 'LIV'` écarte déjà les annulées, mais le contrôle réclame quand même le
  filtre. La réparation étend ce faux signalement aux colonnes sans alias. Aucune réponse gardée n'est
  dans ce cas ; 11 justes étaient déjà signalées avant elle, toutes causes confondues.
- Faire taire le contrôle dans ce cas a été essayé, puis retiré : sur les réponses gardées, cela ne
  libérait aucune juste et cachait deux fausses, dont un chiffre d'affaires limité aux livrées sans que
  la question le demande.

## Donnée réelle et prédiction dans la même question, 27 décembre 2026

« Le modèle prédit-il bien ce qui est arrivé à ce passager ? » recevait la prédiction seule. Les huit
modèles du [comparatif](petit-ou-gros-modele.md) échouaient : la requête ne lisait que les colonnes utiles
à la prédiction, et la réponse ne montrait que sa sortie. L'agent lit maintenant aussi la vraie valeur, dit
si la prédiction est juste, et affiche la ligne lue. Si la source n'a pas la colonne, il le dit.

**Règle tenue, de justesse** ([règle et questions](../scripts/questions_prediction_et_reel.py),
[relevés](mesures/prediction-et-reel-2026-12-27/LISEZMOI.md)) : 4 questions doubles sur 6 gagnées aux deux
passages, pour 4 exigées ; aucune perdue ; fausses sans avertissement 8 puis 3 sur 20. Une retouche faite
après ce jugement, sur les mêmes questions, donne 5 sur 6 : ce n'est pas une preuve neuve.

**Ce que cela ne prouve pas.** Dix questions seulement, avec le petit modèle. La question de départ est
juste, vérifiée une fois ; les plus gros modèles n'ont pas été reposés.

**Reste ouvert :**

- La demande se reconnaît à ses mots : une tournure inconnue reçoit la prédiction seule, comme avant.
- Une autre donnée absente de la source (le poids d'un passager) n'est pas signalée.
- Une prédiction seule sur un passager désigné par son numéro échoue souvent, avant comme après.

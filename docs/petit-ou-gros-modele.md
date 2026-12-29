# Quel modèle pour l'agent, sur une carte de moins de 24 Go ?

> Le résultat en une page, avec la carte de 16 Go et le nombre de personnes : [performances](performances.md). Ici, la règle et le détail.

Deux questions : les réponses fausses viennent-elles du petit modèle (Qwen3.5-4B, en service), et
quel modèle le remplacerait selon la carte ? Même agent, mêmes questions, mêmes sources : seul le
modèle change, comme si l'on en branchait un autre dans l'application.

Première version de cette règle : commit `626da2c` (petit contre Gemma 26B seulement). Élargie le
27 décembre 2026 (`9a71736`), puis ramenée à un seul réglage pour tous (`40676e0`), toujours avant
toute mesure sur les 60 questions. La liste des modèles en ligne et le budget ont été changés le même
jour à 22h10, avant tout appel en ligne, mais après la mesure du petit et pendant celle de Gemma
26B : les questions, les réglages, les classes et la lecture n'ont pas bougé.

## Règle de lecture, écrite avant toute mesure

**Questions.** 60, tirées au sort (graine 20261227) dans les jeux déjà mesurés dont la valeur
attendue est un nombre connu : 13 comptages, 8 « nombre et montant » (il n'en existe que huit),
13 en étapes, 13 durées, 13 sur le dictionnaire de `ventes`. Écartées avant le tirage : trois
questions qui demandent une seconde source, et celles dont la bonne réponse est « absent ».
Personne n'a regardé lesquelles le petit réussit.

**Biais connu.** Questions, consignes et contrôles ont été réglés avec le petit modèle. Cela joue
contre tous les autres : un gain est plutôt sous-estimé, une absence de gain ne prouve pas grand-chose.

**Modèles.** Fiches dans `scripts/modeles_compares.json`.

| Modèle | Où | Fichier 4 bits | Contexte 16 384 (calculé) | Place, avec 1 Go de calcul | Carte |
|---|---|---|---|---|---|
| Qwen3.5-4B | service | 2,7 Go | 0,3 | 4,0 | 8 Go |
| Muse-Glimmer-1.5-30B | en ligne | 15,7 (UD-Q4_K_XL) | 0,2 | 16,9 | 24 Go |
| Inkling-2-Mini | en ligne | 16,6 | 0,4 | 18,0 | 24 Go |
| Qwen3.8-27B | en ligne | 16,6 | 0,6 | 18,2 | 24 Go |
| Gemma 4 26B-A4B | local | 16,8 | 0,4 | 18,2 | 24 Go |
| Nemotron-3.5-Lightning-30B-A3B | en ligne | 18,9 (IQ4_XS) | 0,1 | 20,0 | 24 Go |
| Qwen4-35B-A3B | en ligne | 20,5 (IQ4_XS) | 0,2 | 21,7, plus 11,5 hors de la carte | 24 Go |
| DeepSeek V4.1 Flash (décembre) | en ligne | — | — | ne tient pas | repère, hors classement |

Licences : Apache 2.0, sauf Nemotron, sous OpenMDW 1.1. Celle-ci autorise l'usage commercial, la
modification et la revente, sans condition sur les réponses produites. Deux obligations : joindre la
licence et les mentions d'origine si l'on redistribue le modèle, et la perdre si l'on attaque en
justice en affirmant que le modèle viole un brevet ou un droit d'auteur. Aucune garantie, et les
droits de tiers sont à vérifier par l'utilisateur. Inkling renvoie en plus à une charte d'usage de
son éditeur, non lue ici.

La plus grosse requête relevée sur deux jours fait 8 932 jetons, prompt et réponse : 16 384 suffisent.
Le contexte est calculé pour une requête à la fois, en précision q8, depuis l'architecture publiée ;
le Go de calcul est une estimation. Rien n'est prévu pour l'écran ni pour les deux autres modèles du
service.

**Réglages.** Un seul pour tous, celui de l'agent en service : température 0, réflexion coupée,
4 096 jetons écrits au plus, code de `979293b`. Muse-Glimmer ne coupe pas sa
réflexion : niveau « low ». Inkling la réduit au minimum sans la couper tout à fait, d'après sa fiche.
Les réglages conseillés par les éditeurs (température 0,7 ou 1) ne sont pas suivis : cela peut
desservir un modèle. S'il tourne en boucle ou rend des réponses vides à 0, c'est noté, et un essai
avec les réglages de son éditeur est ajouté après, à part, sans changer le verdict.
Une différence reste : le serveur du petit ajoute `presence_penalty` 1,5, que les autres n'ont pas.
Elle fait partie du service en place.

**En local.** Le petit : deux passages, quatre questions de front. Gemma 26B : deux passages,
une question à la fois. Leurs délais ne se comparent donc pas directement : le petit est ralenti par ses
quatre questions simultanées.

**En ligne.** Un seul fournisseur et une seule précision par modèle, 4 bits quand elle existe, sans
repli, `data_collection: deny` ; écrits dans la fiche avant l'appel et dans chaque relevé. Une version
4 bits d'un fournisseur n'est pas le fichier qui tournerait en local : le résultat reste optimiste.
Gemma 26B n'étant posé qu'en local, l'effet de la compression n'est pas mesuré. Les délais en ligne
sont ceux du fournisseur : ils ne se comparent pas aux délais locaux.

**Budget.** Plan réécrit le 27 décembre à 22h30, après le petit (deux passages) et les premiers
passages de Gemma 26B, Qwen4 et Inkling, dont les résultats étaient connus. Questions, réglages,
classes et lecture ne changent pas. 3,00 dollars pour la suite, en plus des 0,09 déjà dépensés. Le pire
coût de chaque requête est réservé avant l'envoi, le coût réel est journalisé après
(`scripts/guichet.py`). Un seul modèle payant à la fois, par un verrou ; Nemotron gratuit et Gemma en
local peuvent tourner à côté. Limite connue : si le banc est tué, les appels en vol à cet instant
(trois au plus) peuvent être facturés sans figurer au journal.

**Deux passages pour tous**, sauf Muse, sous condition. Ordre payant : premiers passages de Qwen3.8-27B,
DeepSeek et Muse ; puis seconds passages de Qwen4, Inkling, Qwen3.8, DeepSeek et Muse. Muse coûte à lui
seul la moitié du budget : il ne fait son second passage que si, au premier, il est à 2 questions
justes ou moins du meilleur candidat classé dont le premier passage est complet à ce moment-là. Sinon
il s'arrête là, et `etat` le dit. Nemotron gratuit : un passage par jour. Chaque modèle est d'abord
essayé sur une question hors tirage (outils, fournisseur, réflexion, coût). Qwen3.8 passe par Inferact
vLLM (nvfp4), sinon ModelRun (fp4) : Darkbloom refuse la description des outils de l'agent pour deux
autres modèles.

Les passages déjà faits du petit, de Gemma 26B, de Qwen4 et d'Inkling restent valables, **sans trace
complète** : réponses, verdicts, SQL et coût sont gardés, pas les requêtes ni les réponses brutes. Les
13 premières réponses de Nemotron sont mises de côté, non comptées : il repart du début.

**Trace.** Chaque appel est gardé en entier dans `var/modeles/echanges/` (hors git), sans la clé.
Chaque réponse porte l'heure, le commit, les réglages envoyés, le fournisseur réel, le coût réel et une
empreinte des questions et des bases. Le code de l'agent et ses sources restent ceux de `979293b`
pendant tout le comparatif, défauts connus compris : le banc refuse de partir s'ils ont changé.

**Version gratuite.** Nemotron passe par sa version gratuite (Nvidia, nvfp4, 20 requêtes par minute)
si la clé a droit à 1 000 requêtes gratuites par jour, sinon par la version payante ; jamais les deux
dans un même relevé. Le fournisseur gratuit peut garder les requêtes, sans `data_collection: deny` :
seules des bases inventées partent.

**Classes.** Celles des mesures précédentes : juste, fausse sans avertissement, avertie, sans réponse.
Une panne du fournisseur ne compte pas : elle va dans un fichier à part, la question reste à faire, et
le modèle s'arrête après cinq pannes de suite. Une réponse vide, un outil mal appelé ou un contexte
dépassé restent des erreurs du modèle. Un appel en ligne attend 180 secondes, puis est refait trois
fois au plus.

**Lecture.** Une question est gagnée si le candidat y est juste plus souvent que le petit, sur les
mêmes passages ; perdue dans l'autre sens. Un écart n'est « démontré » que par un test du signe exact
sur gagnées contre perdues, à 5 %, corrigé pour le nombre de candidats (Holm). Avec un seul passage,
ou un passage incomplet, le résultat est dit provisoire.

| Constat, contre `petit` | Réponse à « est-ce le petit modèle ? » |
|---|---|
| aucun candidat démontré | non démontré |
| un candidat démontré, qui répare net au moins la moitié de ce que le petit manque | oui, surtout le modèle |
| un candidat démontré, moins de la moitié | en partie seulement |

**Choix par carte** (8, 12, 16, 24 Go). Le plus de justes parmi ceux qui tiennent. Entre deux
candidats que le test du signe ne sépare pas à 5 %, le moins gourmand en mémoire l'emporte. Un
candidat qui donne plus de fausses sans avertissement que le petit n'est pas recommandé. Le ou les
deux meilleurs sont à confirmer en local, compressés, avant toute mise en service.

**Vitesse.** Elle décrit ; elle ne départage que deux candidats à justesse égale, après la mémoire. En
ligne, c'est la vitesse du fournisseur, pas celle de la carte. Celle qui compte sera mesurée en local,
sur les finalistes.

**Échecs restants.** Ceux de Gemma 26B et du meilleur candidat sont lus en entier et rangés dans une
seule case : erreur du modèle ; défaut de l'agent (consigne, contrôle, étape perdue) ; document de la
source ; question ou valeur attendue discutable. Le verdict ne change pas après cette lecture.

## Résultats, 27 décembre 2026

Relevés et sortie complète de `comparer` : `docs/mesures/modeles-2026-12-27/`.

| Modèle | Justes sur 60, passages 1 et 2 | Fausses sans avertissement | Gagnées / perdues contre le petit | Place |
|---|---|---|---|---|
| Qwen3.5-4B, en service | 48, 46 | 10, 10 | | 4,0 Go |
| Muse Glimmer 1.5 | 58, 57 | 2, 3 | 14 / 1 | 16,9 Go |
| Inkling 2 Mini | 58, 57 | 2, 3 | 13 / 2 | 18,0 Go |
| Qwen3.8-27B | 58, 56 | 2, 3 | 13 / 1 | 18,2 Go |
| Gemma 4 26B-A4B, en local | 57, 57 | 3, 3 | 13 / 1 | 18,2 Go |
| Qwen4-35B-A3B | 57, 57 | 3, 3 | 13 / 2 | 21,7 Go |
| Nemotron 3.5 Lightning | 48, 47 | 9, 11 | 10 / 8 | 20,0 Go |
| DeepSeek V4.1 Flash, repère | 59, 59 | 1, 1 | 14 / 0 | ne tient pas |

**Est-ce le petit modèle ? Oui, surtout.** Pour cinq candidats l'écart est démontré, et ils réparent 77 à
81 % de ce que le petit manque. Nemotron ne fait pas mieux que le petit (second passage le 28 décembre, `comparaison-nemotron.txt`).

**Choix par carte.** 8, 12 et 16 Go : le petit, seul de la liste à y tenir. 24 Go : le test du signe ne
sépare aucun des cinq ; la règle retient alors le moins gourmand, Muse Glimmer 1.5. C'est un choix sur
la mémoire, pas sur la justesse, à confirmer en local et compressé.

**Échecs restants de Muse et de Gemma 26B.**

| Question | Qui | Case |
|---|---|---|
| `passager-puis-prediction` | les deux, deux fois (et tous les autres) | défaut de l'agent : il rend la prédiction sans la comparer au sort réel ; [corrigé après le comparatif](releve-de-livraison.md#donnée-réelle-et-prédiction-dans-la-même-question-27-décembre-2026) |
| `heures-rouen` | Muse, deux fois | défaut de l'agent : table coupée à 10 000 lignes ; la réponse le dit, mais en pied seulement, et compte comme fausse. Annoncé en tête depuis, [mesure à faire](../scripts/questions_table_coupee.py) ; la coupe elle-même reste |
| `classe-puis-part` | Gemma deux fois, Muse une fois | erreur du modèle : part prise sur le mauvais total |
| `rennes-les-deux` | Gemma, deux fois | erreur du modèle : commandes annulées ôtées aussi du comptage |

**Mémoire et vitesse.** Gemma 26B en local : 36 jetons écrits et 689 lus par seconde, 25 s par question
en médiane, 15,7 Go au plus sur la carte (tout compris) et 8,8 Go en mémoire vive pour son conteneur.
Qwen3.8 a une fois redemandé 131 fois la liste des sources : une requête de 29 166 jetons, au-delà
des 16 384 prévus en local.

**Non mesuré.** Second passage de Nemotron. Les candidats en ligne sur une vraie carte, dans le fichier
compressé qui y tournerait. Des questions dont la bonne réponse est « absent », ou qui demandent deux
sources.

## Gemma 4 26B en version plus légère : règle écrite avant toute mesure

28 décembre 2026. Même modèle, fichier plus compressé : `gemma-4-26B-A4B-it-UD-IQ4_XS.gguf` (13,6 Go,
unsloth), contre `gemma-4-26B-A4B-it-Q4_K_M.gguf` (16,8 Go) mesuré la veille. Fiche : `gemma-26b-leger`.
But : une carte de 16 Go. Le gros fichier y laisse les experts d'au moins 12 couches sur 30 en mémoire vive.

**Mesure.** Les mêmes 60 questions, deux passages, une question à la fois, mêmes réglages, même moteur,
même code d'agent (`979293b`), contexte de 16 384. `chat` est déchargé, `embed` et `rerank` restent.
Les passages du gros fichier ne sont pas refaits.

**Justesse gardée** si les deux conditions sont vraies :
- le moins bon des deux passages fait au moins 55 justes sur 60 ;
- 3 questions au plus sont perdues aux deux passages, c'est-à-dire justes deux fois avec le gros
  fichier et jamais avec le léger.

**Vitesse utile** si le temps médian par question baisse d'un tiers au moins. Le plus lent des deux
passages du léger est comparé au plus rapide du gros (23,65 s ; l'autre fait 24,55 s) : 15,8 s au plus.

**La règle est tenue** si la justesse est gardée et la vitesse utile. Un passage incomplet ne donne pas
de verdict. Les scores se lisent sur 60, au moins bon passage, jamais additionnés.

**Place sur la carte.** Essai d'abord avec toutes les couches sur la carte (`--n-cpu-moe 0`). Sous WSL, un
modèle trop gros peut se charger quand même en débordant dans la mémoire du PC : il est dit « en entier
sur la carte » seulement si le journal du moteur le montre et si la vitesse ne s'effondre pas. Sinon, la
répartition est choisie avant les 60 questions, sur une même requête hors tirage, d'après la vitesse seule,
jamais d'après les réponses. Elle est ensuite la même pour les deux passages.

### Résultat : règle tenue

Relevés : `docs/mesures/gemma-leger-2026-12-28/`. Verdict : `scripts/verdict_leger.py`.

| | Gros fichier, 16,8 Go | Léger, 13,6 Go |
|---|---|---|
| Justes sur 60, au moins bon passage | 57 | 57 |
| Temps médian par question, passages 1 et 2 | 23,65 et 24,55 s | 10,5 et 10,45 s |
| Jetons lus / écrits par seconde | 689 / 36 (passage 2) | 2 146 / 61 (moins bon passage) |
| Pic sur la carte, tout compris | 15,7 Go | 15 962 Mio sur 16 380 |
| Couches sur la carte | 30, experts d'au moins 12 en mémoire vive | toutes (31 sur 31, sortie comprise) |

Perdue aux deux passages : `classe-puis-age`. Gagnée aux deux : `rennes-les-deux`.

**Deux des trois échecs du léger viennent du correcteur, pas du modèle.** `classe-puis-age` et
`classe-puis-part` donnent les bonnes valeurs, mais écrivent « 1ère classe », que le motif attendu
(« 1re », « première », « classe 1 ») ne reconnaît pas. Le score officiel reste 57 : le correcteur n'est pas
changé après coup. Le troisième, `passager-puis-prediction`, est le défaut de l'agent déjà connu.

**Place.** Le modèle seul prend 13 453 Mio (poids 12 952, contexte 341, calcul 161) ; `embed`, `rerank` et
l'écran 2 364. Rien ne déborde dans la mémoire du PC : la mémoire partagée de Windows monte de 867 Mo,
dont 788 que le moteur y met toujours. `chat` prend 5,2 Go de plus : il en manque 4,9 pour le garder.
Une première mesure a été coupée à 9h22 par une requête d'une autre application à `chat` ; la question en
cours a été reposée.

**Non vérifié.** Les délais du gros fichier datent de la veille, non refaits le même jour. Des textes plus
longs que 5 460 jetons, plusieurs questions à la fois, d'autres applications que cet agent.

## Rejouer

`scripts/mesurer_modeles.sh`. `scripts/mesure_modeles.py etat` dit où en est chaque modèle et la
commande pour reprendre ; `rejuger` recalcule les verdicts sans appel ; `verifier` contrôle les relevés. Ou `scripts/mesure_modeles.py` seul, avec n'importe quelle adresse
compatible OpenAI et le nom de la variable qui porte la clé.

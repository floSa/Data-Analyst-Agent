# Quel modèle pour l'agent, sur une carte de moins de 24 Go ?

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

## Rejouer

`scripts/mesurer_modeles.sh`. `scripts/mesure_modeles.py etat` dit où en est chaque modèle et la
commande pour reprendre ; `rejuger` recalcule les verdicts sans appel ; `verifier` contrôle les relevés. Ou `scripts/mesure_modeles.py` seul, avec n'importe quelle adresse
compatible OpenAI et le nom de la variable qui porte la clé.

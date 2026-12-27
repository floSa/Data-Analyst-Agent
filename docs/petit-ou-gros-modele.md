# Les réponses fausses viennent-elles du petit modèle ?

Même agent, mêmes questions, mêmes sources ; seul le modèle change. A : `chat` du service central
(Qwen3.5-4B). B : Gemma 4 26B-A4B, sur la même machine.

## Règle de lecture, écrite avant toute mesure (27 décembre 2026)

**Questions.** 60, tirées au sort (graine 20261227) dans les jeux déjà mesurés dont la valeur
attendue est un nombre connu : 13 comptages, 8 « nombre et montant », 13 en étapes, 13 durées,
13 sur le dictionnaire de `ventes`. Il n'existe que huit questions « nombre et montant » : toutes
sont prises. Ont été écartées avant le tirage les trois questions qui demandent une seconde source,
et celles dont la bonne réponse est « absent ». Personne n'a regardé lesquelles le petit réussit.

**Biais connu.** Ces questions, les consignes et les contrôles de l'agent ont été réglés avec le
petit modèle. Cela joue contre le gros : un gain mesuré est plutôt sous-estimé, et une absence de
gain ne prouve pas que le gros serait inutile avec des consignes écrites pour lui.

**Réglages.** Réflexion coupée, température 0, 4 096 jetons écrits au plus, 16 384 jetons de
contexte, une question à la fois, 600 s par appel pour les deux. Le code est celui de `979293b`.
Une différence reste : le service donne au petit une pénalité de répétition (`presence_penalty`
1,5) que le gros n'a pas. Elle fait partie du service tel qu'il est. Si le temps le permet, le
petit est reposé sans elle, pour information : cela ne change pas le verdict.

**Classes.** Celles des mesures précédentes (`classer`, puis `decision_filtre.classe`) : juste,
fausse sans avertissement, avertie, sans réponse. Une panne du serveur se repose deux fois, puis
compte « sans réponse ».

**Verdict.** Écart apparié, question par question, sur les justes, avec 95 % de chaque côté :

| Condition | Réponse à la question |
|---|---|
| borne basse de l'écart à 0 ou moins | non démontré : l'écart peut venir du hasard |
| borne basse au-dessus de 0, et le gros répare au moins la moitié de ce que le petit manque, pertes déduites | oui, surtout le modèle |
| borne basse au-dessus de 0, moins de la moitié | en partie seulement |

Avec deux passages complets des deux modèles, le verdict porte sur les deux ; sinon sur le premier.
Les fausses sans avertissement sont données à part, avec le même calcul. Les genres (8 à 13
questions) ne donnent lieu à aucun verdict séparé.

**Échecs restants du gros.** Chacun est lu en entier et rangé dans une seule case : erreur du
modèle ; défaut de l'agent (consigne, contrôle, étape perdue) ; document de la source ; question ou
valeur attendue discutable. Le verdict chiffré ne change pas après cette lecture.

## Rejouer

`scripts/mesurer_modeles.sh` (service et conteneur d'essai) ou `scripts/mesure_modeles.py` seul,
qui accepte n'importe quelle adresse compatible OpenAI.

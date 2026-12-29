# Performances : quelle carte, quel modèle, quel résultat

**Sur une carte de 16 Go, prendre Gemma 4 26B, version légère : 57 réponses justes sur 60, en 11 secondes, pour une personne à la fois.** C'est le seul modèle essayé sur cette carte qui atteint le seuil fixé d'avance, 54 sur 60.

Le réglage livré par défaut reste le petit modèle, plus facile à loger. Pour suivre ce conseil : `DAA_LLM_MODEL=gemma-4-26b-lite` dans `.env`, si le service de modèles propose ce nom.

## La configuration mesurée

| Élément | Valeur |
|---|---|
| Carte graphique | NVIDIA RTX 4060 Ti, **16 Go** (16 380 Mio), pilote 621.40 |
| Processeur, mémoire | AMD Ryzen 5 9600X, 31 Go vus par Linux (WSL 2) |
| Service de modèles | LLM-Service : llama.cpp derrière llama-swap et LiteLLM |
| Version de l'agent | `979293b`, 27 décembre 2026. Les corrections publiées depuis ne sont pas dans ces chiffres |
| Données | bases de démonstration, inventées |

**Une RTX 4060 simple n'a que 8 Go.** Le modèle conseillé n'y tient pas : voir [les autres cartes](#et-sur-une-autre-carte-).

## Les trois modèles, sur cette carte

60 questions dont la réponse est un nombre connu, posées deux fois. Un programme corrige. Le moins bon des deux passages compte.

| Modèle | Fichier | Justes sur 60 | Fausses sans avertir | Une réponse sur deux en | Place sur la carte |
|---|---|---:|---:|---:|---:|
| **Gemma 4 26B légère**, `gemma-4-26b-lite` | UD-IQ4_XS, 13,6 Go | **57** | **3** | 10,9 s | 13,3 Gio |
| Qwen3.5 4B, `chat`, par défaut | Q4_K_M, 2,7 Go | 48 | 8 | 12,6 s | 5,2 Gio |
| Gemma 4 E4B, `gemma-4-e4b` | Q4_K_M | 43 | 14 | 8,3 s | 5,1 Gio |

« Fausses sans avertir » est le chiffre à surveiller : un résultat faux, présenté comme sûr.

La place est celle du modèle seul. Deux petits modèles d'aide restent aussi sur la carte : avec Gemma légère, elle est presque pleine.

## Combien de personnes à la fois ?

20 questions par essai. Chaque personne enchaîne sans pause. Le tableau donne le temps sous lequel arrivent 95 % des réponses. La limite est de 30 secondes.

| Modèle | 1 personne | 2 | 4 | 8 | Tient |
|---|---:|---:|---:|---:|---|
| **Gemma 4 26B légère** | 16,3 s | 33,3 s | 60,5 s | 105,3 s | **1 personne** |
| Qwen3.5 4B | 26,2 s | 38,3 s | 48,3 s | 100,6 s | 1 personne |
| Gemma 4 E4B | 20,4 s | 17,2 s | 26,1 s | 49,4 s | 4 personnes |

Aucune panne, à aucun essai. De vraies personnes lisent entre deux questions : il en passerait sans doute davantage, ce n'est pas mesuré.

**Avec l'assistant documents sur la même carte** ([RAG-Agent-Chat](https://github.com/floSa/RAG-Agent-Chat)), une personne sur chacun, 20 questions, deux passages :

| Montage | Une question aux données, à deux | La plus lente |
|---|---:|---:|
| Un modèle différent par assistant | 60 s | 73 s |
| **Gemma légère pour les deux** | **16 s** | **25 s** |

La carte ne peut pas garder les deux modèles : elle passe son temps à les échanger. **Partager un seul modèle vaut mieux.** Ces données d'essai étaient très petites.

## Et sur une autre carte ?

Les modèles plus gros ont été interrogés chez des fournisseurs en ligne, avec les mêmes 60 questions, posées deux fois. **Leur justesse est mesurée. Leur vitesse et leur place sur votre carte ne le sont pas** : la place est calculée.

| Carte | Modèle | Justes sur 60 | Place calculée | Essayé sur une vraie carte |
|---|---|---:|---:|---|
| 8 Go, dont la RTX 4060 | Qwen3.5 4B | 46 à 48 | 4,0 Go ; 5,2 Gio mesurés | oui, mais sur celle de 16 Go |
| **16 Go, dont la RTX 4060 Ti 16 Go** | **Gemma 4 26B légère** | **57** | 13,6 Go de fichier | **oui** |
| 24 Go | Muse Glimmer 1.5 30B | 57 | 16,9 Go | non |
| 24 Go | Inkling 2 Mini | 57 | 18,0 Go | non |
| 24 Go | Qwen3.8 27B | 56 | 18,2 Go | non |
| 24 Go | Gemma 4 26B, fichier plus gros | 57 | 18,2 Go | en partie : 25 s par question, une part hors de la carte |
| 24 Go, plus 11,5 Go hors de la carte | Qwen4 35B-A3B | 57 | 21,7 Go | non |
| 24 Go | Nemotron 3.5 Lightning 30B | 47 | 20,0 Go | non |
| ne tient pas | DeepSeek V4.1 Flash, comme repère | 59 | | non |

- **Une carte de 24 Go ne donne pas de réponses plus justes ici.** Elle laisserait de la place pour deux modèles, ou plus de personnes. C'est un calcul, pas un essai.
- Trois séries ont été faites avec Qwen3.5 4B : 46, 47 et 48 au moins bon passage. Un écart d'une ou deux questions ne veut donc rien dire.
- Un petit modèle gratuit de plus, Flint, a été arrêté au tri : 3 justes sur 8.

Détail, licences et règle : [quel modèle pour l'agent](petit-ou-gros-modele.md).

## Vérifier ces chiffres

Tout est dans [`mesures/performances-2026-12-28/`](mesures/performances-2026-12-28/) : les 60 questions et leur réponse attendue, les 360 réponses, les temps de chaque essai de charge, le correcteur. Cette commande recalcule les deux premiers tableaux, sauf la taille des fichiers et la place sur la carte. Elle n'appelle aucun modèle :

```bash
python docs/mesures/performances-2026-12-28/recalculer.py
```

Les réponses des modèles en ligne sont dans [`mesures/modeles-2026-12-27/`](mesures/modeles-2026-12-27/). Les relevés de l'essai à deux assistants ne sont pas publiés.

Pour mesurer un autre modèle, la qualité se rejoue avec [`scripts/mesurer_modeles.sh`](../scripts/mesurer_modeles.sh). L'essai à plusieurs personnes a été fait avec EvalScope, par un banc qui n'est pas publié.

## Ce que ces chiffres ne disent pas

- **60 questions, toutes avec un nombre pour réponse.** Rien ici sur les graphiques, ni sur les questions sans réponse possible.
- **Les questions et les consignes ont été réglées avec le petit modèle.** Cela désavantage les autres.
- **Des bases inventées.** Refaire la mesure sur vos données avant de décider.
- **Les temps ne valent que pour cette machine**, avec la carte réservée à l'essai.

# Donner à l'agent le sens d'une nouvelle base

Un document peut expliquer à l'agent chaque table et chaque champ : c'est le **dictionnaire**
de la source, un fichier Markdown transmis avant chaque requête. Cette page dit comment en obtenir un
premier jet sans tout écrire à la main.

**Ce que cela change, mesuré le 27 décembre 2026** sur 48 questions neuves dont la réponse dépend du
sens des données :

| | Sans document | Brouillon non relu | Écrit à la main |
|---|---:|---:|---:|
| Justes | 15 | 29 | **35** |
| Fausses, sans avertissement | 23 | 15 | **9** |
| « Je ne sais pas » | 10 | 4 | 4 |

Un brouillon peut donc servir en attendant, mais le relire en vaut la peine : il laisse 15 réponses
fausses, contre 9 avec le texte écrit à la main. [Détail et limites](#mesure--résultat-27-décembre-2026).

## Les étapes

| | À faire | Qui |
|---|---|---|
| 1 | Déclarer la source dans le catalogue ([AJOUTER-UNE-SOURCE.md](AJOUTER-UNE-SOURCE.md)) | technique |
| 2 | Lancer le brouillon | technique |
| 3 | Répondre à la liste de questions | une personne qui connaît la base |
| 4 | Reporter les réponses, supprimer chaque « À CONFIRMER », relire les sens proposés | les deux |
| 5 | Renommer le fichier, le déclarer (`dictionary:`), lancer le contrôle | technique |
| 6 | Poser trois ou quatre questions dont la réponse est connue | une personne qui connaît la base |

```bash
uv run python scripts/brouillon_dictionnaire.py sources/metier/catalogue.yaml ventes
uv run python scripts/couverture_dictionnaires.py sources/metier/catalogue.yaml
```

- La première écrit `ventes.brouillon.md` et `ventes.questions.md` dans `dictionnaires/`. Elle refuse
  de remplacer un fichier existant. `--sans-modele` se passe du modèle local : il ne reste alors que
  ce que la base prouve.
- La seconde nomme les tables et colonnes que le dictionnaire oublie, et les sections que le plafond
  de 8 000 caractères coupe. Elle échoue s'il en manque : à relancer après un changement de schéma.
- Les règles d'écriture : [rediger-un-dictionnaire-de-source.md](rediger-un-dictionnaire-de-source.md).

## Ce que la base prouve, et ce qu'il faut demander

| Lu dans la base, affirmé | Supposé, marqué « À CONFIRMER » |
|---|---|
| type, vides, bornes, valeurs fréquentes, format des codes | le sens d'une table, d'une colonne, d'un code |
| `-1` est la seule valeur négative, sur 9 lignes | `-1` veut dire « non renseigné » |
| une quantité est négative pour les sorties, positive pour les entrées | |
| le TTC vaut toujours 1,2 fois le HT | le chiffre d'affaires se lit hors taxes |
| le total d'une commande égale la somme de ses lignes | |
| une jointure non déclarée, si toutes les valeurs se retrouvent en face | |
| | les lignes annulées sont à écarter des sommes |

**Données personnelles.** Une colonne de noms, d'adresses, de courriels ou de téléphones est
reconnue à son nom ou à la forme de ses valeurs. Aucune de ses valeurs n'est écrite ni montrée au
modèle par cette commande. La reconnaissance n'est pas infaillible : un nom de famille seul dans une
colonne au nom neutre passe. **Relire le brouillon avant de le partager.** À l'inverse, un libellé
sans rapport avec une personne (`regions.nom`) est masqué par prudence : le compléter à la main.

## Un exemple réel

Source `production`, l'atelier. Le brouillon écrit, sans aide :

> **`arrets_machine.duree_minutes` = -1** (9 lignes) : absence de valeur probable (À CONFIRMER).
> Moyenne, somme, minimum, maximum : `WHERE duree_minutes <> -1`. Compter les lignes ne demande aucun
> filtre. `0` (8 lignes) est une vraie valeur (À CONFIRMER).

La question posée : « `duree_minutes` vaut -1 sur 9 lignes. Est-ce « non renseigné » ? Et 0 est-il une
vraie mesure ? » L'atelier répond : -1, l'arrêt est encore ouvert ; 0, une fausse alerte. Le texte
relu devient :

> **`arrets_machine.duree_minutes` = -1** (9 lignes) : l'arrêt est encore ouvert, sa durée n'est pas
> connue. Moyenne, somme, minimum, maximum : `WHERE duree_minutes <> -1`. Compter les arrêts ne
> demande aucun filtre. `0` (8 lignes) est une vraie durée : une fausse alerte.

## Limites

- **Les suppositions du modèle se trompent.** Sur les bases d'essai, il a écrit que
  `stations.nb_points` compte les bornes installées, alors que c'est le nombre prévu, et que la
  classe d'un passager du Titanic est celle d'un « billet d'avion ». Il n'a proposé aucun sens pour
  les codes `T`, `I`, `E` et `LIV`, `EXP`, `ANN` : ils restent dans la liste de questions.
- **Ce qui ne se voit pas dans les données n'est pas trouvé** : un écart normal entre deux sources,
  un mot du métier, une colonne à ne plus utiliser.
- **Les nombres cités datent du jour du brouillon.** Retirer ceux qui vont changer.
- **Une grande base dépasse le plafond.** Les règles sont en tête, donc gardées ; des tables de la fin
  sont coupées, et la commande le dit. Relever `DAA_DICTIONARY_MAX_CHARS` ou découper la source.
- **Chaque table est lue en entier plusieurs fois.** Préférer une copie à une grande base en service.
- Essayé sur les dix sources d'essai, avec et sans modèle, et sans modèle sur quatre autres. Pas
  encore sur une base réelle.

## Mesure : règle de décision (26 décembre 2026, 22 h 03)

Écrite **avant** toute question posée au modèle.

**Ce qui est comparé**, sur les dix sources d'essai, application entière :

- **A** : aucun dictionnaire ;
- **B** : le brouillon de `brouillon_dictionnaire.py`, avec le modèle, tel qu'il sort, non relu ;
- **C** : le dictionnaire écrit à la main.

`filtre_des_sommes` est retiré des trois : une base neuve n'en déclare pas, et le code imposerait la
règle à la place du dictionnaire. Les brouillons sont figés dans le dépôt avant la mesure.

**Les questions** ([mesure_dictionnaire_assiste.py](../scripts/mesure_dictionnaire_assiste.py)) :
48 dont la réponse dépend du sens des données, 12 témoins où les noms du schéma suffisent. Une fois
dans chaque version, trois demandes à la fois, 85 minutes au plus. Une question compte si les trois
versions y ont répondu. Moins de 36 questions de sens complètes : « non concluant ».

**Taille.** Une question sur trois ratée sans dictionnaire : un dictionnaire qui en répare 60 %
(16 points) est vu 82 fois sur 100, 40 % (10 points) 63 fois. Près d'une sur deux ratée : 99 et 90
fois. Un écart de moins de 10 points peut passer inaperçu.

**Règle.** Écart apparié, bornes à 95 % de chaque côté (`decision_filtre.py`), sur les questions de
sens ; « fausse » veut dire sans avertissement.

1. *Un dictionnaire sert* si la borne basse de C − A sur les justes dépasse 0, et si les fausses de
   C ne dépassent pas celles de A.
2. *Un brouillon non relu peut être branché en attendant* si la borne basse de B − A sur les justes
   dépasse 0, si les fausses de B ne dépassent pas celles de A, et s'il perd au plus un témoin.
   Sinon, il ne sert qu'à préparer la relecture.
3. *Il vaut le texte écrit à la main* si la borne basse de B − C sur les justes dépasse −10 points.

**Biais connu.** Les règles du brouillon ont été écrites après lecture des dictionnaires à la main
de ces mêmes sources. Le résultat de B est donc un maximum, pas ce qu'on aura sur une base inconnue.

## Mesure : résultat (27 décembre 2026)

60 questions posées dans les trois versions, mesure complète, en deux fois (22 h 36 et 0 h 07), code
et questions inchangés ([réponses](mesures/dictionnaire-assiste-2026-12-26/releve-partiel.jsonl)).

| Écart sur les 48 questions de sens | Justes | Fausses |
|---|---|---|
| Écrit à la main, contre aucun | **+41,7 points** (de +27,1 à +56,2) | −29,2 (de −43,8 à −14,6) |
| Brouillon, contre aucun | **+29,2 points** (de +14,6 à +43,8) | −16,7 (de −31,2 à −2,1) |
| Brouillon, contre écrit à la main | −12,5 points (de −22,9 à −2,1) | +12,5 (de +4,2 à +20,8) |

1. **Un dictionnaire sert** : règle tenue.
2. **Un brouillon non relu peut être branché en attendant** : règle tenue, aucun témoin perdu sur 12.
3. **Il ne vaut pas le texte écrit à la main** : règle non tenue.

**À savoir :**

- Le gain dépend de la source. `stocks` passe de 2 à 8 justes sur 8. `ventes` ne gagne rien : 5 justes
  sur 12 sans document, 4 avec le brouillon, 5 avec le texte écrit à la main.
- Même avec le meilleur document, 9 réponses sur 48 sont fausses sans avertissement, et un témoin
  sur 12 est perdu.
- Le brouillon profite de règles écrites en connaissant ces sources : sur une base inconnue, attendre
  moins.
- `filtre_des_sommes` était retiré des trois versions : ces chiffres ne sont pas ceux de l'application
  livrée. Une réponse par question, données de démonstration, version du code `ca176cb`.

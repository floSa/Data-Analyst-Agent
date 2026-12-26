# Donner à l'agent le sens d'une nouvelle base

Oui, un document peut expliquer à l'agent chaque table et chaque champ : c'est le **dictionnaire**
de la source, un fichier Markdown transmis avant chaque requête. Cette page dit comment en obtenir un
premier jet sans tout écrire à la main.

**Ce qui n'est pas établi.** L'effet d'un brouillon sur la justesse des réponses n'est pas mesuré. Un
brouillon non relu ne se branche donc pas.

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

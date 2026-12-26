# Dictionnaire — `titanic` (brouillon à relire)

Sans mention : lu dans la base. « À CONFIRMER » : supposition, à vérifier.

## Règles de calcul

- **Règle par défaut : AUCUN filtre.** Un comptage, un classement ou une somme porte sur toutes les lignes, sauf dans les cas nommés ci-dessous.

## `titanic` — 891 lignes

Une ligne : un passager du Titanic avec ses informations personnelles et de voyage (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `PassengerId` | Identifiant unique assigné à chaque passager dans la liste (À CONFIRMER) ; identifie la ligne |
| `Survived` | Indicateur binaire de survie, 0 pour décédé, 1 pour survivant (À CONFIRMER) ; valeurs : `0` (549), `1` (342) ; sens À CONFIRMER : `0` = Décédé au cours du voyage, `1` = A survécu jusqu'à l'arrivée |
| `Pclass` | Classe sociale du billet d'avion ou de train pris par le passager (À CONFIRMER) ; valeurs : `3` (491), `1` (216), `2` (184) ; sens À CONFIRMER : `1` = Première classe sociale supérieure, `2` = Deuxième classe sociale moyenne, `3` = Troisième classe sociale inférieure |
| `Name` | Nom complet et prénoms du passager tel qu'enregistrés dans les documents (À CONFIRMER) ; données personnelles possibles, valeurs non montrées |
| `Sex` | Genre biologique du passager, masculin ou féminin selon l'inscription (À CONFIRMER) ; valeurs : `male` (577), `female` (314) |
| `Age` | 177 vides, de 0.42 à 80 |
| `SibSp` | Nombre de frères, soeurs et époux vivant avec le passager avant le voyage (À CONFIRMER) ; de 0 à 8 |
| `Parch` | Nombre d'enfants ou autres parents voyageant avec le passager (À CONFIRMER) ; de 0 à 6 |
| `Ticket` | Numéro unique attribué au billet d'embarquement par la compagnie maritime (À CONFIRMER) ; 681 valeurs différentes |
| `Fare` | Prix total payé pour le billet, incluant les frais de service et l'assurance (À CONFIRMER) ; de 0 à 512.329 |
| `Cabin` | Code de la cabine ou chambre d'hôtel où le passager était logé à bord (À CONFIRMER) ; 687 vides, 147 valeurs différentes |
| `Embarked` | Port d'embarquement initial du navire, identifié par une lettre unique (À CONFIRMER) ; 2 vides, valeurs : `S` (644), `C` (168), `Q` (77) ; sens À CONFIRMER : `C` = Port de Cherbourg en France, `Q` = Port de Queenstown en Irlande, `S` = Port de Southampton en Angleterre |

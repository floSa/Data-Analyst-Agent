# Dictionnaire — `referentiel` (brouillon à relire)

Sans mention : lu dans la base. « À CONFIRMER » : supposition, à vérifier.

## Règles de calcul

- **Règle par défaut : AUCUN filtre.** Un comptage, un classement ou une somme porte sur toutes les lignes, sauf dans les cas nommés ci-dessous.
- **`referentiel.statut`** : compter les lignes de `referentiel` ne demande aucun filtre.

## `referentiel` — 150 lignes

Une ligne : Ligne du référentiel listant les stations de mesure avec leurs identifiants, régions, statuts et nombre de points (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `code_station` | Code unique identifiant la station dans le référentiel (À CONFIRMER) ; identifie la ligne, format `ST-nnn` |
| `libelle_station` | Nom descriptif complet de la station géographique (À CONFIRMER) ; 150 valeurs différentes |
| `region` | Région française où est située la station de mesure (À CONFIRMER) ; valeurs : `Nouvelle-Aquitaine` (27), `Bretagne` (26), `Grand Est` (26), `Pays de la Loire` (26), `Normandie` (24), `Occitanie` (21) |
| `statut` | Statut opérationnel ou en retrait de la station (À CONFIRMER) ; valeurs : `ACT` (120), `RET` (30) |
| `date_mise_en_service` | Date d'installation et de mise en service de la station (À CONFIRMER) ; de 2019-01-01 à 2024-06-14 |
| `nb_points` | Nombre de points de mesure équipant la station (À CONFIRMER) ; valeurs : `2` (51), `4` (47), `6` (30), `8` (22) |

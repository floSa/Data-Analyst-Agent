# Dictionnaire — `production` (brouillon à relire)

Sans mention : lu dans la base. « À CONFIRMER » : supposition, à vérifier.

## Règles de calcul

- **Règle par défaut : AUCUN filtre.** Un comptage, un classement ou une somme porte sur toutes les lignes, sauf dans les cas nommés ci-dessous.
- **`arrets_machine.duree_minutes` = -1** (9 lignes) : absence de valeur probable (À CONFIRMER). Moyenne, somme, minimum, maximum : `WHERE duree_minutes <> -1`. Compter les lignes ne demande aucun filtre. `0` (8 lignes) est une vraie valeur (À CONFIRMER).

## `arrets_machine` — 70 lignes

Une ligne : Enregistrement d'un arrêt de machine avec son identifiant unique, la machine concernée, la date, la durée et le motif (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `arret_id` | identifie la ligne |
| `machine_id` | clé étrangère vers `machines.machine_id` |
| `date_arret` | Date du début de l'arrêt de la machine au format date (À CONFIRMER) ; de 2025-01-03 à 2025-12-31 |
| `duree_minutes` | Durée totale de l'arrêt exprimée en minutes, peut être négative (À CONFIRMER) ; de -1 à 468 |
| `motif` | Motif ou cause de l'arrêt de la machine tel que décrit dans le texte (À CONFIRMER) ; valeurs : `changement d'outil` (19), `rupture d'approvisionnement` (17), `défaut qualité` (14), `maintenance préventive` (10), `panne mécanique` (10) |

## `ateliers` — 3 lignes

Une ligne : un atelier de production au sein du site (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `atelier_id` | identifie la ligne |
| `code_atelier` | Code alphanumérique identifiant l'atelier (À CONFIRMER) ; voir le contenu |
| `libelle` | Nom descriptif de l'atelier en français (À CONFIRMER) ; voir le contenu |
| `site` | Localisation géographique ou nom du site (À CONFIRMER) ; voir le contenu |

Contenu entier (`atelier_id` / `code_atelier` / `libelle` / `site`) :

- 1 / AT-CAD / Cadrage et soudure / Nantes
- 2 / AT-PEI / Peinture et finition / Nantes
- 3 / AT-ASS / Assemblage final / Saint-Herblain

## `machines` — 9 lignes

Une ligne : Une machine utilisée dans l'atelier des Cycles du Ponant pour la fabrication de vélos en 2025 (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `machine_id` | identifie la ligne |
| `code_machine` | Code unique identifiant la machine par son numéro (À CONFIRMER) ; format `M-nnn` |
| `atelier_id` | clé étrangère vers `ateliers.atelier_id` |
| `libelle` | Nom descriptif de la machine utilisé dans l'atelier (À CONFIRMER) ; voir le contenu |
| `annee_installation` | Année d'installation de la machine dans l'atelier (À CONFIRMER) ; de 2014 à 2022 |

Contenu entier (`machine_id` / `code_machine` / `atelier_id` / `libelle` / `annee_installation`) :

- 1 / M-001 / 1 / Banc de soudure TIG nº 1 / 2016
- 2 / M-002 / 1 / Banc de soudure TIG nº 2 / 2019
- 3 / M-003 / 1 / Cintreuse de tubes / 2014
- 4 / M-004 / 2 / Cabine de peinture poudre / 2018
- 5 / M-005 / 2 / Four de polymérisation / 2018
- 6 / M-006 / 2 / Poste de marquage / 2021
- 7 / M-007 / 3 / Ligne d'assemblage A / 2015
- 8 / M-008 / 3 / Ligne d'assemblage B / 2020
- 9 / M-009 / 3 / Banc de contrôle final / 2022

## `ordres_fabrication` — 140 lignes

Une ligne : un ordre de fabrication unique pour la production de vélos en 2025 (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `of_id` | identifie la ligne |
| `code_of` | Code unique identifiant l'ordre de fabrication (À CONFIRMER) ; format `OF-nnnn` |
| `code_produit` | Code du produit vélo fabriqué dans cet ordre (À CONFIRMER) ; format `VEL-nn` |
| `machine_id` | clé étrangère vers `machines.machine_id` |
| `date_lancement` | Date d'initialisation de la production du vélo (À CONFIRMER) ; de 2025-01-04 à 2025-12-28 |
| `quantite_produite` | Nombre total de vélos finis produits dans l'ordre (À CONFIRMER) ; de 5 à 60 |
| `quantite_rebut` | Nombre de vélos non conformes ou détruits lors de la fabrication (À CONFIRMER) ; valeurs : `0` (68), `1` (41), `3` (18), `2` (13) |

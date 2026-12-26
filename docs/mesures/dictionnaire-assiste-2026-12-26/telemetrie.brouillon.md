# Dictionnaire — `telemetrie` (brouillon à relire)

Sans mention : lu dans la base. « À CONFIRMER » : supposition, à vérifier.

## Règles de calcul

- **Règle par défaut : AUCUN filtre.** Un comptage, un classement ou une somme porte sur toutes les lignes, sauf dans les cas nommés ci-dessous.
- **`releves_puissance.puissance_kw` = -1** (16 447 lignes) : absence de valeur probable (À CONFIRMER). Moyenne, somme, minimum, maximum : `WHERE puissance_kw <> -1`. Compter les lignes ne demande aucun filtre. `0` (44 197 lignes) est une vraie valeur (À CONFIRMER).
- **Joindre `bornes_suivies` vers `incidents_reseau`, `bornes_suivies` vers `releves_puissance` répète chaque ligne de la première table** : ne pas sommer ses colonnes après cette jointure.

## `bornes_suivies` — 380 lignes

Une ligne : Ligne représentant une borne électrique suivie dans le réseau (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `borne_id` | identifie la ligne |
| `code_borne` | Code alphanumérique identifiant la borne (À CONFIRMER) ; format `BRN-nnnn` |
| `code_station` | Code alphanumérique identifiant la station (À CONFIRMER) ; format `ST-nnn` |
| `puissance_nominale_kw` | Puissance nominale en kilowatts (À CONFIRMER) ; de 7.4 à 300 |

## `incidents_reseau` — 240 lignes

Une ligne : un incident réseau sur une borne spécifique avec ses dates et sa cause (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `incident_id` | identifie la ligne |
| `borne_id` | clé étrangère vers `bornes_suivies.borne_id` |
| `debut_incident` | Date et heure de début de l'incident réseau (À CONFIRMER) ; de 2025-07-01 à 2025-08-29 |
| `fin_incident` | Date et heure de fin de l'incident réseau (À CONFIRMER) ; de 2025-07-01 à 2025-08-30 |
| `cause` | Cause principale du dysfonctionnement réseau (À CONFIRMER) ; valeurs : `mise à jour logicielle` (65), `surchauffe` (62), `défaut modem` (61), `coupure secteur` (52) |

## `releves_puissance` — 547 200 lignes

Une ligne : Enregistrement horaire de la puissance et de la température d'une borne suivie (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `releve_id` | identifie la ligne |
| `borne_id` | clé étrangère vers `bornes_suivies.borne_id` |
| `horodatage` | Date et heure exacte du relevé de puissance (À CONFIRMER) ; de 2025-07-01 à 2025-08-29 |
| `puissance_kw` | Puissance électrique mesurée en kilowatts (À CONFIRMER) ; de -1 à 150 |
| `temperature_c` | Température ambiante mesurée en degrés Celsius (À CONFIRMER) ; de -16.6 à 56.8 |

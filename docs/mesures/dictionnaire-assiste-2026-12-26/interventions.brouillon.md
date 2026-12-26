# Dictionnaire — `interventions` (brouillon à relire)

Sans mention : lu dans la base. « À CONFIRMER » : supposition, à vérifier.

## Règles de calcul

- **Règle par défaut : AUCUN filtre.** Un comptage, un classement ou une somme porte sur toutes les lignes, sauf dans les cas nommés ci-dessous.
- **`interventions.duree_indispo_min` = -1** (108 lignes) : absence de valeur probable (À CONFIRMER). Moyenne, somme, minimum, maximum : `WHERE duree_indispo_min <> -1`. Compter les lignes ne demande aucun filtre.

## `interventions` — 900 lignes

Une ligne : Enregistrement d'une intervention de maintenance ou d'incident signalée sur une station spécifique (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `intervention_id` | Identifiant unique de la ligne dans la table (À CONFIRMER) ; identifie la ligne |
| `station_libelle` | Nom descriptif de la station concernée par l'intervention (À CONFIRMER) ; 150 valeurs différentes |
| `date_signalement` | Date et heure où le problème a été signalé (À CONFIRMER) ; de 2025-01-01 à 2025-12-31 |
| `date_resolution` | Date et heure à laquelle le problème a été résolu (À CONFIRMER) ; de 2025-01-05 à 2026-01-12 |
| `nature` | Type ou catégorie de l'intervention ou de l'incident (À CONFIRMER) ; valeurs : `maintenance préventive` (157), `communication réseau perdue` (155), `défaut de paiement carte` (155), `écran illisible` (152), `borne hors service` (141), `câble endommagé` (140) |
| `duree_indispo_min` | Durée en minutes d'indisponibilité de la station, valeur négative possible (À CONFIRMER) ; de -1 à 2880 |
| `technicien` | Nom du technicien responsable de l'intervention (À CONFIRMER) ; données personnelles possibles, valeurs non montrées |

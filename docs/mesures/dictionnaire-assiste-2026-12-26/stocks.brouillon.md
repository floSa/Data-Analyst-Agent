# Dictionnaire — `stocks` (brouillon à relire)

Sans mention : lu dans la base. « À CONFIRMER » : supposition, à vérifier.

## Règles de calcul

- **Règle par défaut : AUCUN filtre.** Un comptage, un classement ou une somme porte sur toutes les lignes, sauf dans les cas nommés ci-dessous.
- **`mouvements.quantite` est signée** : négative pour `sens` = 'SOR', positive pour 'ENT'. Un volume se somme pour un seul côté, en valeur absolue : `sum(abs(quantite)) ... WHERE sens IN ('SOR')`. Sommée sans filtre, elle donne la variation nette, et rien d'autre.

## `entrepots` — 3 lignes

Une ligne : les caractéristiques d'un entrepôt utilisé par Cycles du Ponant (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `code_entrepot` | Identifiant unique de l'entrepôt (À CONFIRMER) ; identifie la ligne |
| `ville` | Localisation géographique de l'entrepôt (À CONFIRMER) ; voir le contenu |
| `surface_m2` | Superficie totale en mètres carrés (À CONFIRMER) ; de 1900 à 4200 |
| `responsable` | Nom du responsable de l'entrepôt (À CONFIRMER) ; données personnelles possibles, valeurs non montrées |

Contenu entier (`code_entrepot` / `ville` / `surface_m2`) :

- E-NAN / Nantes / 4200
- E-LYO / Lyon / 2800
- E-LIL / Lille / 1900

## `mouvements` — 480 lignes

Une ligne : Enregistrement d'un mouvement de stock (entrée ou sortie) pour un produit spécifique dans un entrepôt donné (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `mouvement_id` | Identifiant unique de la ligne du tableau des mouvements (À CONFIRMER) ; identifie la ligne |
| `date_mouvement` | Date et heure exacte où le mouvement a eu lieu (À CONFIRMER) ; de 2025-01-02 à 2025-12-30 |
| `code_produit` | Code identifiant le produit concerné par le mouvement (À CONFIRMER) ; format `ACC-nn`, `VEL-nn` |
| `code_entrepot` | jointure vérifiée, non déclarée, vers `entrepots.code_entrepot` |
| `sens` | Indique si le mouvement est une entrée ou une sortie de stock (À CONFIRMER) ; valeurs : `SOR` (294), `ENT` (186) |
| `quantite` | Quantité de produits échangée, négative pour les sorties (À CONFIRMER) ; de -15 à 60 |
| `motif` | Raison détaillée du mouvement effectué sur le stock (À CONFIRMER) ; valeurs : `transfert sortant` (100), `expédition client` (99), `rebut` (95), `transfert entrant` (63), `retour client` (62), `réception atelier` (61) |

## `inventaire` — 36 lignes

Une ligne : l'inventaire d'un produit dans un entrepôt au 31 décembre 2025 (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `code_entrepot` | jointure vérifiée, non déclarée, vers `entrepots.code_entrepot` |
| `code_produit` | Code identifiant le produit, préfixe ACC ou VEL suivi d'un numéro (À CONFIRMER) ; format `ACC-nn`, `VEL-nn` |
| `quantite_en_stock` | Nombre d'unités du produit disponibles en stock (À CONFIRMER) ; de 1 à 115 |
| `date_inventaire` | Date et heure de la réalisation de l'inventaire (À CONFIRMER) ; toujours 2025-12-31 |

# Dictionnaire — `ventes` (brouillon à relire)

Sans mention : lu dans la base. « À CONFIRMER » : supposition, à vérifier.

## Règles de calcul

- **Règle par défaut : AUCUN filtre.** Un comptage, un classement ou une somme porte sur toutes les lignes, sauf dans les cas nommés ci-dessous.
- **`commandes.statut`** : compter les lignes de `commandes` ne demande aucun filtre. À CONFIRMER : 'ANN' semble désigner des lignes annulées ; toute somme de montants ou de quantités les écarte (`statut NOT IN ('ANN')`), aucun comptage ne le fait.
- **`commandes.montant_total_eur` est le total de la table `commandes`** : il égale la somme des `lignes_commande.montant_ligne_eur`. Une fois `lignes_commande` jointe, il est répété à chaque ligne : sommer alors `montant_ligne_eur`, jamais `montant_total_eur`.
- **`prix_unitaire_eur` existe dans `lignes_commande`, `produits`** : préciser la table.

## `clients` — 18 lignes

Une ligne : un client inscrit dans le système (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `client_id` | identifie la ligne |
| `code_client` | Code unique du client au format CLI-nn (À CONFIRMER) ; format `CLI-nn` |
| `raison_sociale` | Nom complet de l'entreprise ou individu (À CONFIRMER) ; données personnelles possibles, valeurs non montrées |
| `ville` | Ville d'habitation ou d'activité du client (À CONFIRMER) ; 16 valeurs différentes |
| `canal` | Canal de vente : magasin, en ligne ou grossiste (À CONFIRMER) ; valeurs : `magasin` (10), `en ligne` (4), `grossiste` (4) |
| `date_creation` | Date d'enregistrement du client dans le système (À CONFIRMER) ; de 2022-01-05 à 2024-06-09 |

## `commandes` — 180 lignes

Une ligne : Une commande enregistrée par un client en 2025 avec son identifiant unique et son statut (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `commande_id` | identifie la ligne |
| `code_commande` | Code texte formaté CMD suivi de quatre chiffres alphanumériques (À CONFIRMER) ; format `CMD-nnnn` |
| `client_id` | clé étrangère vers `clients.client_id` |
| `date_commande` | Date du jour où le client a passé la commande (À CONFIRMER) ; de 2025-01-02 à 2025-12-31 |
| `statut` | Statut actuel de la commande : livrée, en expédition ou annulée (À CONFIRMER) ; valeurs : `LIV` (116), `EXP` (48), `ANN` (16) |
| `montant_total_eur` | Montant total de la commande exprimé en euros (À CONFIRMER) ; de 79 à 31886 |

## `lignes_commande` — 463 lignes

Une ligne : Une ligne d'une commande spécifique pour un produit donné (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `ligne_id` | identifie la ligne |
| `commande_id` | clé étrangère vers `commandes.commande_id` |
| `produit_id` | clé étrangère vers `produits.produit_id` |
| `quantite` | Nombre d'unités du produit commandées par le client (À CONFIRMER) ; de 1 à 12 |
| `prix_unitaire_eur` | Coût de vente au détail d'une unité du produit en euros (À CONFIRMER) ; de 39 à 2490 |
| `montant_ligne_eur` | Valeur totale de la ligne, calculée à partir de la quantité et du prix unitaire (À CONFIRMER) ; de 39 à 14940 |

## `produits` — 12 lignes

Une ligne : un produit disponible dans le catalogue des Cycles du Ponant (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `produit_id` | identifie la ligne |
| `code_produit` | Code texte identifiant le produit avec préfixe par famille et numéro (À CONFIRMER) ; format `ACC-nn`, `VEL-nn` |
| `libelle` | Nom ou description textuelle du produit vendu au client (À CONFIRMER) ; voir le contenu |
| `famille` | Catégorie commerciale regroupant les produits similaires entre eux (À CONFIRMER) ; voir le contenu |
| `prix_unitaire_eur` | Prix de vente normalisé en euros pour une unité du produit (À CONFIRMER) ; de 39 à 2490 |

Contenu entier (`produit_id` / `code_produit` / `libelle` / `famille` / `prix_unitaire_eur`) :

- 1 / VEL-01 / Vélo de ville Flâneur / ville / 549.0
- 2 / VEL-02 / Vélo de ville Flâneur électrique / ville / 1890.0
- 3 / VEL-03 / VTT Sentier / tout-terrain / 899.0
- 4 / VEL-04 / VTT Sentier tout suspendu / tout-terrain / 1450.0
- 5 / VEL-05 / Vélo de route Échappée / route / 1290.0
- 6 / VEL-06 / Gravel Grand Raid / route / 1690.0
- 7 / VEL-07 / Vélo cargo Charrette / utilitaire / 2490.0
- 8 / VEL-08 / Vélo pliant Origami / ville / 749.0
- 9 / ACC-01 / Casque Coquille / accessoire / 79.0
- 10 / ACC-02 / Antivol Verrou / accessoire / 49.0
- 11 / ACC-03 / Porte-bagages Cargo léger / accessoire / 39.0
- 12 / ACC-04 / Sacoche Besace / accessoire / 59.0

# Dictionnaire — `ventes` (Postgres, 4 tables)

Le carnet de commandes des Cycles du Ponant : le catalogue produit, les clients,
les commandes et leur détail ligne à ligne. Il ne connaît ni la fabrication
(c'est `production`) ni les mouvements d'entrepôt (c'est `stocks`).

## Le modèle en une phrase

Un **client** passe des **commandes** ; chaque commande porte des **lignes**, et
chaque ligne porte un **produit**.

```
clients ──< commandes ──< lignes_commande >── produits
```

## `clients` — 18 lignes

| Colonne | Sens |
|---|---|
| `client_id` | Clé primaire, interne. |
| `code_client` | Code fonctionnel, `CLI-nn`. |
| `raison_sociale` | Nom du revendeur. Ce sont tous des professionnels. |
| `ville` | Ville du revendeur. |
| `canal` | `magasin` (détaillant physique), `grossiste`, `en ligne`. |
| `date_creation` | Date d'ouverture du compte. Ce n'est **pas** la colonne de référence de la source : la période couverte se lit sur `commandes.date_commande`. |

## `produits` — 12 lignes

| Colonne | Sens |
|---|---|
| `produit_id` | Clé primaire, interne. |
| `code_produit` | Code fonctionnel. **C'est lui qu'on retrouve dans `production` et dans `stocks`**, jamais `produit_id`. `VEL-nn` pour un vélo, `ACC-nn` pour un accessoire. |
| `libelle` | Nom commercial. |
| `famille` | `ville`, `tout-terrain`, `route`, `utilitaire`, `accessoire`. |
| `prix_unitaire_eur` | Prix catalogue, en **euros**, hors taxes. |

**8 vélos** (`VEL-01` à `VEL-08`) et **4 accessoires** (`ACC-01` à `ACC-04`).
Les vélos sont fabriqués à l'atelier ; les accessoires sont **achetés à un
fournisseur** et revendus tels quels. C'est pour cela que `production` n'en
connaît que 8 là où cette source en connaît 12 : l'écart est un fait du métier,
pas une donnée manquante.

## `commandes` — 180 lignes

| Colonne | Sens |
|---|---|
| `commande_id` | Clé primaire. |
| `code_commande` | Code fonctionnel, `CMD-nnnn`. |
| `client_id` | Clé étrangère vers `clients`. |
| `date_commande` | Date de prise de commande. **C'est la colonne de référence de la source.** |
| `statut` | Code de **trois lettres** : `LIV` livrée, `EXP` expédiée, `ANN` annulée. Voir le piège nº 1. |
| `montant_total_eur` | Total de la commande, en euros hors taxes. Il vaut exactement la somme des `montant_ligne_eur` de ses lignes. **C'est un total de NIVEAU COMMANDE** : il ne se somme jamais après une jointure vers `lignes_commande`. Voir le piège nº 2. |

## `lignes_commande` — 463 lignes

| Colonne | Sens |
|---|---|
| `ligne_id` | Clé primaire. |
| `commande_id`, `produit_id` | Clés étrangères. |
| `quantite` | Nombre d'unités commandées. Toujours **positive** : pas de retours ici. |
| `prix_unitaire_eur` | Prix appliqué, hors taxes. Toujours égal au prix catalogue du produit : aucune remise n'est pratiquée. |
| `montant_ligne_eur` | `quantite * prix_unitaire_eur`, en euros hors taxes. |

Une commande porte de 1 à 4 lignes, et jamais deux fois le même produit.

---

## Les pièges de cette source

### 1. `statut` : les annulées sortent des euros et des unités, pas des comptages

| Code | Sens | Nombre |
|---|---|---|
| `LIV` | Livrée au client | 116 |
| `EXP` | Expédiée, non encore livrée | 48 |
| `ANN` | Annulée avant expédition — rien n'est parti, rien n'est facturé | 16 |

**Toute somme ou moyenne d'euros ou d'unités : `statut <> 'ANN'`.** Chiffre
d'affaires, recette, panier moyen, unités vendues ou expédiées, au total comme
par produit ou par famille. `statut` vit dans `commandes` : quand la question
descend au produit, il faut **joindre `commandes`** pour pouvoir filtrer.

```sql
SELECT p.famille, sum(l.montant_ligne_eur), sum(l.quantite)
FROM lignes_commande l
JOIN commandes o ON o.commande_id = l.commande_id
JOIN produits p ON p.produit_id = l.produit_id
WHERE o.statut <> 'ANN' GROUP BY p.famille
```

**Tout comptage de commandes, de lignes ou de clients, et toute part de ces
comptages : AUCUN filtre.** Les 180 commandes ont été reçues, quel que soit leur
statut et le mot employé (bons, affaires, dossiers). Filtrer sans raison coûte
aussi cher qu'oublier. Seule exception : la question nomme elle-même un statut
(« livrées », « annulées »).

**Un nombre ET un montant dans la même question : deux requêtes**, la première
sans filtre, la seconde avec `statut <> 'ANN'`.

| Ce qu'on demande | Filtre | Le bon résultat |
|---|---|---|
| « combien de commandes en 2025 ? » | aucun | **180** — et non 164 |
| « combien de lignes de commande ? » | aucun | **463** |
| « quel chiffre d'affaires sur 2025 ? » | `statut <> 'ANN'` | **1 496 743,00 €** — et non 1 636 093,00 € |
| « quel est notre meilleur client ? » | `statut <> 'ANN'` | **Vélocité Bordeaux**, 170 149,00 € |
| « quel produit s'est le plus vendu ? » | `statut <> 'ANN'` | **ACC-03**, 264 unités |

### 2. `montant_total_eur` est au niveau de la COMMANDE, pas de la ligne

Joindre `commandes` à `lignes_commande` **répète l'en-tête** : une commande de
quatre lignes apporte quatre fois son `montant_total_eur`. La somme gonfle (2,57
lignes par commande) et la **moyenne** penche vers les commandes à plusieurs
lignes — sans erreur, sans avertissement.

**Ne joindre QUE ce dont on a besoin.** Un chiffre d'affaires ou un panier moyen
par client ou par canal se calcule sur `commandes` et `clients` seules.

**« Les commandes qui contiennent… »** : la condition va dans un `EXISTS`, qui
garde une ligne par commande. Le filtre suit la règle du piège nº 1 :

```sql
-- Combien contiennent un vélo de route ? Un comptage, aucun filtre : 70
SELECT count(*) FROM commandes o
WHERE EXISTS (SELECT 1 FROM lignes_commande l
  JOIN produits p ON p.produit_id = l.produit_id
  WHERE l.commande_id = o.commande_id AND p.famille = 'route')

-- Leur montant moyen ? Des euros, annulées exclues : 13 130,82
SELECT avg(o.montant_total_eur) FROM commandes o
WHERE o.statut <> 'ANN' AND EXISTS (SELECT 1 FROM lignes_commande l
  JOIN produits p ON p.produit_id = l.produit_id
  WHERE l.commande_id = o.commande_id AND p.famille = 'route')
```

**L'exception :** le chiffre d'affaires **par produit, famille ou référence**. On
somme alors `montant_ligne_eur`, **jamais** `montant_total_eur`.

| Ce qu'on demande | Ce qu'on somme | Le bon résultat |
|---|---|---|
| CA par canal, `commandes` + `clients` | `montant_total_eur` | magasin **862 229 €**, en ligne **331 499 €**, grossiste **303 015 €** |
| CA par canal, après jointure aux lignes | `montant_total_eur` | **FAUX** : 2 630 871 / 1 017 293 / 949 647 |
| CA par produit | `montant_ligne_eur` | le seul chemin possible |

### 3. `produits` ne dit pas ce qui est fabriqué

Les 12 produits de cette table sont ce que l'entreprise **vend**. Pour savoir ce
qu'elle **fabrique**, il faut `production`, qui n'en connaît que 8. Répondre
« 12 » à une question sur la fabrication est faux, et répondre « 8 » à une
question sur le catalogue de vente l'est aussi.

### 4. Aucune jointure par clé technique avec les autres sources

`produit_id` et `client_id` sont internes à cette base. Le seul identifiant
partagé avec `production` et `stocks` est **`code_produit`** : une jointure sur
`produit_id` vers une autre source rapprocherait des lignes au hasard.

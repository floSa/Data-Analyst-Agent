# Dictionnaire — `facturation` (brouillon à relire)

Sans mention : lu dans la base. « À CONFIRMER » : supposition, à vérifier.

## Règles de calcul

- **Règle par défaut : AUCUN filtre.** Un comptage, un classement ou une somme porte sur toutes les lignes, sauf dans les cas nommés ci-dessous.
- **`factures.statut_paiement`** : compter les lignes de `factures` ne demande aucun filtre.
- **`factures`** : `montant_ttc_eur` = `montant_ht_eur` multiplié par 1.2. C'est le même montant, hors taxes et toutes taxes comprises : ne jamais les additionner. Sans précision, `montant_ht_eur` (À CONFIRMER).
- **`factures.montant_ht_eur` n'égale pas la somme des `lignes_facture.montant_ht_eur`** (1 172 cas sur 1 172). Pour un total, prendre `factures` (À CONFIRMER) ; `lignes_facture` sert à répartir.
- **Joindre `factures` vers `lignes_facture` répète chaque ligne de la première table** : ne pas sommer ses colonnes après cette jointure.
- **`montant_ht_eur` existe dans `factures`, `lignes_facture`** : préciser la table.

## `factures` — 1 200 lignes

Une ligne : Une facture émise pour un client dans une période donnée (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `facture_id` | Identifiant unique de la facture (À CONFIRMER) ; identifie la ligne |
| `code_client` | Code identifiant le client (À CONFIRMER) ; format `CLI-nnnn` |
| `periode` | Période mensuelle de facturation (À CONFIRMER) ; format `AAAA-MM` |
| `date_emission` | Date d'émission de la facture (À CONFIRMER) ; de 2025-01-31 à 2025-12-27 |
| `date_echeance` | Date d'échéance du paiement (À CONFIRMER) ; de 2025-03-02 à 2026-01-26 |
| `montant_ht_eur` | Montant hors taxes en euros (À CONFIRMER) ; de 12.37 à 939.96 |
| `montant_ttc_eur` | Montant total avec taxes en euros (À CONFIRMER) ; de 14.84 à 1127.95 |
| `statut_paiement` | valeurs : `payee` (736), `impayee` (245), `en_attente` (219) |

## `lignes_facture` — 4 800 lignes

Une ligne : Une ligne d'une facture détaillant un poste tarifaire appliqué à une station spécifique avec la consommation et le montant (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `ligne_id` | Identifiant unique de la ligne dans la table (À CONFIRMER) ; identifie la ligne |
| `facture_id` | jointure vérifiée, non déclarée, vers `factures.facture_id` |
| `code_station` | Code identifiant la station de service où la facturation a eu lieu (À CONFIRMER) ; format `ST-nnn` |
| `code_tarif` | jointure vérifiée, non déclarée, vers `postes_tarifaires.code_tarif` |
| `energie_kwh` | Quantité d'électricité consommée en kilowattheures (À CONFIRMER) ; de 1.09 à 219.97 |
| `montant_ht_eur` | Montant total hors taxes de la ligne en euros (À CONFIRMER) ; de 2.04 à 259.93 |

## `postes_tarifaires` — 4 lignes

Une ligne : un tarif électrique disponible pour les factures clients (À CONFIRMER).

| Colonne | Sens et contenu |
|---|---|
| `code_tarif` | Code unique identifiant le tarif (À CONFIRMER) ; identifie la ligne |
| `libelle` | Description textuelle du tarif (À CONFIRMER) ; voir le contenu |
| `prix_kwh_eur` | Prix au kilowattheure en euros (À CONFIRMER) ; de 0 à 0.45 |
| `tva_pct` | Pourcentage de taxe sur la valeur ajoutée (À CONFIRMER) ; toujours 20 |

Contenu entier (`code_tarif` / `libelle` / `prix_kwh_eur` / `tva_pct`) :

- BASE / Tarif de base, sans engagement / 0.45 / 20
- HP / Heures pleines, abonnés / 0.38 / 20
- HC / Heures creuses, abonnés / 0.22 / 20
- ABO / Forfait mensuel illimité / 0.0 / 20

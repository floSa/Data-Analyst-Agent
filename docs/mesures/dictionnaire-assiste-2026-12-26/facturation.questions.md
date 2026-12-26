# Questions sur `facturation`

À poser à une personne qui connaît la base. Reporter chaque réponse dans le brouillon, à la place de « À CONFIRMER ».

1. `factures.statut_paiement` vaut `payee`, `impayee`, `en_attente`. Que veut dire chaque valeur ? Lesquelles faut-il écarter d'une somme (montants, quantités) ? D'un comptage ?
2. Un « chiffre d'affaires » se lit-il sur `factures.montant_ht_eur` ou `factures.montant_ttc_eur` ?
3. `factures.montant_ht_eur` et la somme de `lignes_facture.montant_ht_eur` diffèrent. Lequel fait foi pour un total ?
4. Hors taxes ou toutes taxes : `postes_tarifaires.prix_kwh_eur` ?

Puis relire le sens proposé pour chaque table et chaque colonne.

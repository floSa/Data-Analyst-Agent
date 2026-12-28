# Tables lues en entier dans un croisement, 28 décembre 2026

Dix questions et leur règle : `scripts/questions_tables_entieres.py`, écrites avant la mesure.
A coupe à 10 000 lignes et prévient (`temoin-table-coupee`), B lit tout (`tables-entieres`).

## Petit modèle : règle NON TENUE

`decision.txt`. Sur les 6 paires où A et B ont croisé les deux sources, B donne 2 réponses justes et A
aucune ; il en fallait 3 de plus. Une réponse de B est encore annoncée partielle : le plan était passé par
l'analyse Python, qui garde son plafond de 10 000 lignes. **Aucun gain annoncé.**

Aucune panne ne vient de la correction : les autres échecs sont ceux du modèle. Il n'a pas croisé les
sources 8 fois sur 14 avec A et 7 avec B, a compté des bornes au lieu de relevés (`muets-chademo`), ou a
épuisé ses essais (`duree-modem`).

## Même mesure avec un plus gros modèle : écrit avant toute réponse

Le petit modèle échoue avant d'arriver au calcul : il ne peut pas dire si le calcul est réparé. Les mêmes
dix questions, la même règle et les mêmes deux versions sont donc posées à Gemma 4 26B en version légère
(`gemma-4-26b-lite`), qui n'en a vu aucune. Un résultat tenu vaudra pour ce modèle seulement.

    bash scripts/mesurer_table_coupee.sh temoin-table-coupee questions_tables_entieres gemma-4-26b-lite

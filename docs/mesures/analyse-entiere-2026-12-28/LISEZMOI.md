# Tables lues en entier par l'analyse Python, 28 décembre 2026

Dix questions et leur règle : `scripts/questions_analyse_entiere.py`, enregistrées avant toute réponse.
Modèle : Gemma 4 26B légère (`gemma-4-26b-lite`), deux passages. A coupe chaque table à 10 000 lignes
et prévient (`3ba30c3`) ; B lit les tables entières (branche `analyse-entiere`).
Valeurs attendues, sans modèle : `valeurs.py`. Réponses : `A-1.json` à `B-2.json`.

## Résultat : règle TENUE

`decision.txt`. Au moins bon des deux passages : **9 justes sur 10 avec les tables entières, 3 sur 10
avec les tables coupées**. Les sept grosses questions étaient touchées par la coupe, aucune ne l'est
plus. Aucun témoin perdu, aucun débordement du bac à sable, 38,2 s par question contre 38,3 s.

Exemple : « combien de relevés dépassent 35 degrés ? » donnait 77, annoncé partiel ; la réponse est
maintenant 4 145, le bon nombre.

La dixième, `student-week-end`, compte comme manquée selon la règle, et le score n'est pas changé.
B a pourtant répondu 0,216 pour 0,217 attendu : c'est la variante de Welch du même test. Le
correcteur a lu « 0,216 » comme 216, à cause des trois décimales. Avec A, la valeur était fausse
(0,074).

## Limites

- Ce résultat vaut pour ce modèle ; le petit modèle livré par défaut n'a pas été mesuré ici.
- Chaque question nomme une seule source. L'analyse Python qui croise deux sources est vérifiée sans
  modèle seulement : les fichiers contiennent toutes les lignes.
- Les coûts en mémoire et en durée : [ARCHITECTURE.md](../../ARCHITECTURE.md), « Table coupée dans une
  analyse Python ».

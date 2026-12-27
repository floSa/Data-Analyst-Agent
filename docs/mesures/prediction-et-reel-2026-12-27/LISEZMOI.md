# Donnée réelle et prédiction dans la même question, 27 décembre 2026

Dix questions et la règle : `scripts/questions_prediction_et_reel.py`. Petit modèle du service (`chat`),
deux passages. A = version publiée (`8e4ba9f`), B = version corrigée.

- **Jugement** (`decision.txt`, B = `5ec5bcf`) : règle tenue, au seuil exact. 4 questions doubles sur 6
  gagnées aux deux passages, aucune perdue, réponses fausses sans avertir 8 → 3 sur 20.
- **Seconde version** (`seconde-version/`) : une question classée « analyse » sans figure demandée suit le
  même chemin. 5 sur 6, 8 → 2. Mêmes questions, donc un contrôle de non-régression, pas une preuve neuve.

Reste : `poids-absent` (le petit modèle ne signale pas la donnée demandée que la source n'a pas) ;
`prediction-ligne` (prédiction seule, échoue avant comme après : le plan du petit modèle écrit des colonnes
qui n'existent pas, ou invente les valeurs du passager) ; les tournures que `demande_les_deux` ne reconnaît
pas reçoivent la prédiction seule, comme avant.

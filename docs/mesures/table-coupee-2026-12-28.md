# Avertissement sur une table coupée : non démontré, 28 décembre 2026

Dix questions et leur règle : `scripts/questions_table_coupee.py`, écrites avant la mesure. Petit modèle
du service, deux passages, version publiée (A, `6645ac8`) contre version corrigée (B).

La règle demandait que le défaut se montre sur trois questions au moins avec A. Il ne s'est montré que sur
une, `sessions-2024` : 674 sessions annoncées sans réserve avec A, annoncées partielles avec B, aux deux
passages. **Aucun gain annoncé.** Rien n'est abîmé : quatre réponses justes sur vingt avant et après,
aucun témoin perdu, aucune réponse juste accusée.

**Pourquoi.** Six questions sur sept n'atteignent pas la table coupée : l'agent répond qu'il ne sait pas.
Elles étaient posées avec une source de travail déjà choisie, et le petit modèle ne va pas chercher
l'autre. `extrait-interventions` échouait pour une autre raison, un chemin relatif refusé par Docker,
corrigée depuis (`6f47c93`).

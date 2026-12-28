"""Valeurs attendues de `scripts/questions_analyse_entiere.py` : entières, puis coupées.

Sans modèle, sur les sources de `scripts/seed_catalogue_demonstration.py` (DEMO_PG_DSN demandé) :

    uv run python docs/mesures/analyse-entiere-2026-12-28/valeurs.py
"""

import os

import duckdb
import pandas as pd
from scipy import stats
from sqlalchemy import create_engine

telemetrie = duckdb.connect("sources/demonstration/telemetrie.duckdb", read_only=True)
exploitation = create_engine(os.environ["DEMO_PG_DSN"])
for limite in ("", "LIMIT 10000"):
    r = telemetrie.execute(f"SELECT * FROM releves_puissance {limite}").df()
    s = pd.read_sql(f"SELECT * FROM sessions {limite}", exploitation)
    energie, mois = s.energie_kwh.astype(float), s.debut_session.dt.month
    muets = r[r.puissance_kw == -1].groupby(r.horodatage.dt.date).size()
    week_end = s.debut_session.dt.dayofweek >= 5
    print(f"--- {len(r)} relevés, {len(s)} sessions")
    print("releves-chauds", (r.temperature_c > 35).sum())
    print("jour-muet", muets.idxmax(), muets.max())
    print("bornes-arret", (r.puissance_kw == 0).sum())
    print("khi-deux-tarif", stats.chi2_contingency(pd.crosstab(s.statut, s.tarif_id)).statistic)
    print("mois-charge", mois.value_counts().idxmax(), mois.value_counts().max())
    print("mois-energie", energie.groupby(mois).sum().round(1).nlargest(1).to_dict())
    print("student-week-end", stats.ttest_ind(energie[week_end], energie[~week_end]).pvalue)

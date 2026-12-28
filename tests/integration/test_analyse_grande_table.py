"""Une grande table lue par le VRAI bac à sable, sous sa vraie limite de mémoire, sans modèle."""

import shutil
import subprocess
from pathlib import Path

import duckdb
import pytest

from data_analyst_agent.agents.retrieval.duckdb_excel import ecrire_en_csv
from data_analyst_agent.config import Settings
from data_analyst_agent.sandbox.client import SandboxSession, ensure_image

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        shutil.which("docker") is None
        or subprocess.run(["docker", "info"], capture_output=True).returncode != 0,
        reason="démon Docker indisponible",
    ),
]
REGLAGES = Settings(_env_file=None)
COURT = Settings(_env_file=None, sandbox_exec_timeout=8, sandbox_kill_grace=4)


def test_une_table_au_plafond_tient_dans_la_memoire_du_bac_a_sable(tmp_path: Path):
    """Dix colonnes, dont deux dates et un texte : lire, dater, joindre, trier, regrouper."""
    ensure_image(REGLAGES)
    n = REGLAGES.analysis_duckdb_max_rows
    base, csv = tmp_path / "b.duckdb", tmp_path / "sessions.csv"
    with duckdb.connect(str(base)) as connection:
        connection.execute(
            "CREATE TABLE sessions AS SELECT i AS session_id, i % 240 AS borne_id, "
            "i % 900 AS client_id, i % 4 AS tarif_id, "
            "TIMESTAMP '2025-01-01' + i * INTERVAL '30 seconds' AS debut, "
            "TIMESTAMP '2025-01-02' + i * INTERVAL '30 seconds' AS fin, "
            "i % 100 / 4 AS energie, i % 79 / 8 AS montant, "
            f"'T' AS statut, 'commentaire ' || i % 50000 AS note FROM range({n}) t(i)"
        )
    assert ecrire_en_csv(base, "sessions", csv, max_rows=n) is False
    code = (
        "import pandas as pd\n"
        "df = pd.read_csv('/data/sessions.csv', parse_dates=['debut', 'fin'])\n"
        "df['duree'] = (df.fin - df.debut).dt.total_seconds()\n"
        "b = pd.DataFrame({'borne_id': range(240), 'station': [i // 2 for i in range(240)]})\n"
        "m = df.merge(b, on='borne_id').sort_values('debut')\n"
        "print(len(m), m.groupby('station').energie.sum().sum(), m.duree.mean())"
    )

    with SandboxSession(settings=REGLAGES, mounts={csv: "sessions.csv"}) as sandbox:
        resultat = sandbox.execute(code)

    assert resultat.status == "ok", resultat.error
    assert resultat.stdout.split() == [str(n), str(n * 12.375), "86400.0"]


def test_un_code_qui_depasse_la_memoire_echoue_sans_rendre_de_chiffre():
    """Le conteneur est borné : le calcul s'arrête, l'application continue."""
    ensure_image(REGLAGES)
    code = "import numpy as np\na = np.ones((1500, 1024, 128))\nprint('passé', a.sum())"

    with SandboxSession(settings=COURT) as sandbox:
        resultat = sandbox.execute(code)

    assert resultat.status != "ok"
    assert "passé" not in resultat.stdout

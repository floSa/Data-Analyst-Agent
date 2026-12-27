"""Le guichet du comparatif de modèles : budget, coût réel, rien de personnel qui sorte."""

import getpass
import importlib.util
import json
import time
from pathlib import Path

import httpx
import pytest

_spec = importlib.util.spec_from_file_location(
    "guichet", Path(__file__).parents[2] / "scripts" / "guichet.py"
)
guichet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guichet)
PRIX = {"entree": 1.0, "sortie": 10.0}


async def envoyer(g, texte="Combien de commandes ?", reponse=None, entetes=None):
    reponse = reponse or {"provider": "X", "usage": {"cost": 0.01, "prompt_tokens": 9}}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=reponse))
    async with httpx.AsyncClient(transport=transport) as client:
        g.brancher(client)
        corps = {"messages": [{"content": texte}], "max_completion_tokens": 1000}
        await client.post("https://exemple.test/v1", json=corps, headers=entetes)


@pytest.mark.anyio
async def test_le_cout_reel_s_ajoute_et_survit_a_une_reprise(tmp_path):
    g = guichet.Guichet(tmp_path / "d.jsonl", PRIX, credit=1.0)
    await envoyer(g, entetes={"Authorization": "Bearer secret-xyz"})
    await envoyer(g)
    assert g.depense == pytest.approx(0.02)
    assert guichet.Guichet(tmp_path / "d.jsonl", PRIX, 1.0).depense == pytest.approx(0.02)
    assert "secret" not in (tmp_path / "d.jsonl").read_text()


@pytest.mark.anyio
@pytest.mark.parametrize("credit", [0.005, 100.0])
async def test_le_budget_arrete_avant_l_envoi(tmp_path, credit):
    presque = guichet.PLAFOND - 0.005
    (tmp_path / "d.jsonl").write_text(json.dumps({"cout": presque}) + "\n")
    g = guichet.Guichet(tmp_path / "d.jsonl", PRIX, credit)
    with pytest.raises(guichet.Refus):  # 1 000 jetons à 10 $ le million : 0,01 $ au pire
        await envoyer(g)
    assert "budget" in g.arret
    assert g.depense == pytest.approx(presque)


@pytest.mark.anyio
async def test_sans_cout_renvoye_on_compte_le_pire_et_on_arrete(tmp_path):
    g = guichet.Guichet(tmp_path / "d.jsonl", PRIX, 1.0)
    await envoyer(g, reponse={"provider": "X", "usage": {}})
    assert g.arret
    assert g.depense >= 0.01


@pytest.mark.anyio
@pytest.mark.parametrize("texte", [getpass.getuser(), "/home/x/base.db", "a.b@exemple.fr"])
async def test_rien_de_personnel_ne_part(tmp_path, texte):
    g = guichet.Guichet(tmp_path / "d.jsonl", None, None)
    with pytest.raises(guichet.Refus):
        await envoyer(g, f"voir {texte} ici")


def test_un_seul_reglage_et_un_ordre_sans_trou():
    chemin = Path(__file__).parents[2] / "scripts" / "modeles_compares.json"
    fiches = json.loads(chemin.read_text(encoding="utf-8")).values()
    assert all(f["reglages"] == {"temperature": 0.0} for f in fiches)
    assert [f["rang"] for f in fiches if "rang" in f] == [1, 2, 3, 4, 5, 6, 7]


@pytest.mark.parametrize(
    ("valeur", "attendu"), [(1000, 1000), ({"limit": 50, "remaining": 3}, 50), (None, 0), ("?", 0)]
)
def test_limite_gratuite_lue_ou_supposee_nulle(valeur, attendu):
    assert guichet.requetes_gratuites(valeur) == attendu


@pytest.mark.anyio
async def test_le_rythme_espace_les_envois(tmp_path):
    g = guichet.Guichet(tmp_path / "d.jsonl", {"entree": 0, "sortie": 0}, 1.0, par_minute=600)
    depart = time.monotonic()
    for _ in range(4):
        await envoyer(g, reponse={"usage": {"cost": 0}})
    assert time.monotonic() - depart >= 0.3
    assert not g.arret  # un coût nul est un coût renvoyé

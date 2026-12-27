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


async def envoyer(g, texte="Combien de commandes ?", reponse=None, entetes=None, code=200):
    reponse = reponse or {"provider": "X", "usage": {"cost": 0.01, "prompt_tokens": 9}}
    transport = httpx.MockTransport(lambda _: httpx.Response(code, json=reponse))
    async with httpx.AsyncClient(transport=transport) as client:
        suivi = guichet.Suivi(g, nom="m", passage=1)
        suivi.brancher(client)
        corps = {"messages": [{"content": texte}], "max_completion_tokens": 1000}
        await client.post("https://exemple.test/v1", json=corps, headers=entetes)
    return suivi


@pytest.mark.anyio
async def test_le_cout_reel_s_ajoute_et_survit_a_une_reprise(tmp_path):
    g = guichet.Guichet(tmp_path / "d.jsonl", PRIX, credit=1.0)
    await envoyer(g, entetes={"Authorization": "Bearer secret-xyz"})
    await envoyer(g)
    assert g.depense == pytest.approx(0.02)
    assert guichet.Guichet(tmp_path / "d.jsonl", PRIX, 1.0).depense == pytest.approx(0.02)
    assert "secret" not in (tmp_path / "d.jsonl").read_text()


@pytest.mark.anyio
async def test_la_trace_garde_l_echange_sans_la_cle_et_survit_a_une_coupure(tmp_path):
    trace = tmp_path / "echanges" / "m.jsonl.gz"
    g = guichet.Guichet(tmp_path / "d.jsonl", PRIX, 1.0, echanges=trace)
    compte = {"error": {"message": "x"}, "user_id": "user_3MI4abcdefghijklmnop"}
    await envoyer(g, entetes={"Authorization": "Bearer secret-xyz"})
    await envoyer(g, reponse=compte, code=503)
    entier = trace.read_bytes()
    trace.write_bytes(entier + entier[:40])  # tué au milieu d'une écriture
    g = guichet.Guichet(tmp_path / "d.jsonl", PRIX, 1.0, echanges=trace)
    await envoyer(g)
    echanges, place = guichet.lire_echanges(trace)
    assert [e["code"] for e in echanges] == [200, 503, 200]
    assert place == trace.stat().st_size
    assert echanges[0]["requete"]["messages"] == [{"content": "Combien de commandes ?"}]
    assert "secret" not in str(echanges)
    assert "3MI4" not in str(echanges)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("code", "reponse", "panne"),
    [
        (503, {"error": {"message": "surchargé"}}, True),
        (200, {"error": {"message": "fournisseur en erreur"}}, True),
        (200, {"choices": [{"finish_reason": "error"}], "usage": {"cost": 0}}, True),
        (500, {"error": {"message": "Failed to parse tool call arguments as JSON"}}, False),
        (200, {"choices": [{"finish_reason": "stop"}], "usage": {"cost": 0}}, False),
    ],
)
async def test_une_panne_n_est_pas_une_faute_du_modele(tmp_path, code, reponse, panne):
    suivi = await envoyer(
        guichet.Guichet(tmp_path / "d.jsonl", PRIX, 1.0), reponse=reponse, code=code
    )
    assert bool(suivi.defaut) is panne


def test_cinq_pannes_de_suite_arretent(tmp_path):
    g = guichet.Guichet(tmp_path / "d.jsonl", None, None)
    for panne in (True, True, False, True, True, True, True):
        g.compter(panne)
    assert not g.arret
    g.compter(True)
    assert g.arret


def test_un_seul_payant_a_la_fois(tmp_path):
    premier = guichet.verrouiller(tmp_path / "v" / "payant", "déjà pris")
    with pytest.raises(SystemExit, match="déjà pris"):
        guichet.verrouiller(tmp_path / "v" / "payant", "déjà pris")
    premier.close()
    guichet.verrouiller(tmp_path / "v" / "payant", "déjà pris")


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
    assert [f["rang"] for f in fiches if "rang" in f] == [1, 2, 3, 4, 5, 6]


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

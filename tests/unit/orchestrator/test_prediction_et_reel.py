"""Une question qui demande la donnée réelle ET la prédiction reçoit les deux.

« Le modèle prédit-il bien ce qui lui est arrivé ? » ne recevait que la prédiction, avec huit
modèles de langage sur huit : la consigne SQL ne demandait que les colonnes du modèle, et la
réponse ne montrait que sa sortie. Les cas portent sur des iris autant que sur des passagers :
rien ici ne doit tenir à un jeu de données.
"""

import json
from pathlib import Path

import pytest

from data_analyst_agent.agents.inference.reel import demande_les_deux
from data_analyst_agent.agents.inference.registry import Registry
from data_analyst_agent.agents.retrieval.catalog import Catalog, FileSource
from data_analyst_agent.agents.retrieval.etapes import demande_du_code
from data_analyst_agent.config import Settings
from data_analyst_agent.orchestrator.graph import ChatAnswer, Orchestrator
from data_analyst_agent.orchestrator.plan import Plan
from helpers.correspondances import identite
from helpers.scripted_llm import PLANNER, RETRIEVAL, ScriptedLLM, plan_response, text, tool_call

REPO = Path(__file__).parents[3]
MESURES = "sepal_length, sepal_width, petal_length, petal_width"
PASSAGER = "sex, pclass, age, sibsp, parch, fare, embarked"
LES_DEUX = "Le modèle prédit-il bien l'espèce réelle de la fleur 1 ?"


def poser(
    tmp_path: Path, question: str, contenu: str, requete: str, dataset: str = "iris", **plan
) -> tuple[ChatAnswer, ScriptedLLM]:
    """Un tour complet sur un petit CSV, avec le vrai registre ; seul le LLM est scripté."""
    chemin = tmp_path / "releves.csv"
    chemin.write_text(contenu, encoding="utf-8")
    plan = {"capability": "fetch_then_predict", "source": "releves"} | plan
    if plan["capability"] == "fetch_then_predict":
        plan["dataset"] = dataset
    llm = (
        ScriptedLLM()
        .script(PLANNER, [plan_response(Plan(**plan))])
        .script(RETRIEVAL, [tool_call("run_sql", {"query": requete}), text("Ligne lue.")])
    )
    orchestrateur = Orchestrator(
        model=llm.model(),
        catalog=Catalog(
            sources=[FileSource(name="releves", path=chemin, features=identite(dataset))]
        ),
        registry=Registry.load(REPO / "models" / "registry.yaml"),
        settings=Settings(_env_file=None),
    )
    return orchestrateur.ask(question), llm


FLEURS = (
    "id,sepal_length,sepal_width,petal_length,petal_width,Species\n"
    "1,5.1,3.5,1.4,0.2,setosa\n"
    "2,6.0,2.7,5.1,1.6,versicolor\n"  # le modèle dit virginica
)


@pytest.mark.parametrize(
    "question",
    [
        "Prends le passager le plus âgé : le modèle prédit-il bien ce qui lui est arrivé ?",
        "Le passager 17 a-t-il survécu, et que prédit le modèle pour lui ?",
        "Que prédit le modèle pour le passager 100, et quel âge avait-il ?",
        "Le modèle se trompe-t-il sur la fleur 12 ?",
        "Le modèle avait-il raison pour l'îlot 7 ?",
        "Donne-moi le prix réel de cet îlot et celui que tu prédis.",
        "Combien de femmes ont survécu, et combien le modèle en prédit-il ?",
        "Affiche l'âge du passager 5 et prédis sa survie.",
        "Qui était le passager 5, et que prédit le modèle pour lui ?",
    ],
)
def test_la_question_demande_les_deux(question: str):
    assert demande_les_deux(question)


@pytest.mark.parametrize(
    "question",
    [
        "Prédis la survie du passager 10.",
        "Prédis la survie des cinq premiers passagers de la base",
        "Que prédit le modèle pour le passager 5, et avec quelle probabilité ?",
        "Dis-moi, que prédit le modèle pour la fleur 3 ?",
        "Quelle espèce prédit le modèle pour la fleur au pétale le plus long ?",
        "Pour quelle raison le modèle prédit-il cela ?",
        "Que prédit le modèle pour le passager 5, qui voyageait sans famille ?",
        "Quel âge avait le passager 5 ?",
        "Combien de passagers ont réellement survécu ?",
        "quand je te donne un âge, tu prédis quoi ?",
    ],
)
def test_la_question_n_en_demande_qu_une(question: str):
    assert not demande_les_deux(question)


def test_les_deux_valeurs_sont_rendues_et_comparees(tmp_path: Path):
    reponse, llm = poser(
        tmp_path,
        LES_DEUX,
        FLEURS,
        f"SELECT id, {MESURES}, Species AS species FROM releves WHERE id=1",
    )
    assert "Prédiction (iris) : setosa" in reponse.answer
    assert "Donnée réelle (species) : setosa — la prédiction est juste." in reponse.answer
    assert "releves.Species AS species" in llm.prompts_for(RETRIEVAL)[0]


def test_une_prediction_fausse_est_dite_fausse(tmp_path: Path):
    reponse, _ = poser(
        tmp_path, LES_DEUX, FLEURS, f"SELECT id, {MESURES}, Species FROM releves WHERE id=2"
    )
    assert "Prédiction (iris) : virginica" in reponse.answer
    assert "Donnée réelle (species) : versicolor — la prédiction est fausse." in reponse.answer


def test_un_code_est_traduit_et_la_donnee_demandee_est_lue(tmp_path: Path):
    """La cible est codée 0/1 ; l'âge demandé est lu ; la cabine demandée n'existe pas."""
    csv = "id,sex,pclass,age,sibsp,parch,fare,embarked,survived\n7,male,1,80,0,0,30,S,1\n"
    reponse, _ = poser(
        tmp_path,
        "Quel âge et quelle cabine avait le passager 7, et que prédit le modèle ?",
        csv,
        f"SELECT id, {PASSAGER}, survived, NULL AS cabine FROM releves",
        dataset="titanic",
    )
    assert "Prédiction (titanic) : n'a pas survécu" in reponse.answer
    assert "Donnée réelle (survived) : a survécu — la prédiction est fausse." in reponse.answer
    assert "age : 80" in reponse.answer
    assert "cabine : vide ou absent de la source" in reponse.answer


def test_la_source_sans_la_cible_le_dit(tmp_path: Path):
    csv = FLEURS.replace("Species", "remarque")
    reponse, _ = poser(tmp_path, LES_DEUX, csv, f"SELECT id, {MESURES} FROM releves WHERE id=1")
    assert "Prédiction (iris) : setosa" in reponse.answer
    assert "Donnée réelle absente : la source « releves »" in reponse.answer
    assert "species" in reponse.answer


def test_une_cible_vide_ou_non_lue_le_dit(tmp_path: Path):
    csv = FLEURS.replace("setosa", "")
    vide, _ = poser(tmp_path, LES_DEUX, csv, f"SELECT {MESURES}, Species FROM releves WHERE id=1")
    assert "Donnée réelle (species) : vide pour cette ligne." in vide.answer
    oubliee, _ = poser(tmp_path, LES_DEUX, FLEURS, f"SELECT {MESURES} FROM releves WHERE id=1")
    assert "Donnée réelle (species) : non lue" in oubliee.answer


def test_le_reel_reste_quand_la_prediction_manque(tmp_path: Path):
    csv = "id,sepal_length,sepal_width,petal_length,petal_width,species\n1,5.1,3.5,1.4,,setosa\n"
    reponse, _ = poser(tmp_path, LES_DEUX, csv, "SELECT * FROM releves")
    assert "petal_width" in reponse.answer  # la relance
    assert "Donnée réelle (species) : setosa." in reponse.answer
    assert "prédiction est" not in reponse.answer


def test_un_lot_compte_le_reel_et_les_predictions_justes(tmp_path: Path):
    reponse, _ = poser(
        tmp_path,
        "Quelles espèces ont ces fleurs, et le modèle les prédit-il bien ?",
        FLEURS,
        "SELECT * FROM releves",
    )
    assert "setosa : 1 (50%)" in reponse.answer
    assert "virginica : 1 (50%)" in reponse.answer
    assert (
        "Donnée réelle (species) sur 2 lignes — setosa : 1, versicolor : 1. "
        "La prédiction est juste pour 1 ligne(s) sur 2." in reponse.answer
    )


def test_une_regression_donne_l_ecart(tmp_path: Path):
    noms = "med_inc,house_age,ave_rooms,ave_bedrms,population,ave_occup,latitude,longitude"
    csv = f"id,{noms},MedHouseVal\n1,8.3,41,6.9,1.0,322,2.5,37.88,-122.23,4.5\n"
    reponse, _ = poser(
        tmp_path,
        "Quel est le prix réel de l'îlot 1, et que prédit le modèle ?",
        csv,
        "SELECT * FROM releves",
        dataset="california_housing",
    )
    assert "Donnée réelle (MedHouseVal) : 4.5 — écart avec la prédiction : " in reponse.answer


def test_des_valeurs_inventees_par_le_plan_ne_remplacent_pas_la_ligne(tmp_path: Path):
    """Observé avec le petit modèle : le plan inventait un passager, et on prédisait dessus."""
    invente = {"sepal_length": 7.9, "sepal_width": 3.8, "petal_length": 6.4, "petal_width": 2.0}
    reponse, _ = poser(
        tmp_path, LES_DEUX, FLEURS, "SELECT * FROM releves WHERE id=1", features=invente
    )
    assert "Prédiction (iris) : setosa" in reponse.answer


@pytest.mark.parametrize("capacite", ["query", "analyze"])
def test_une_requete_seule_est_completee_par_la_prediction(tmp_path: Path, capacite: str):
    """Classée « requête », elle recevait un avis sur le modèle sans que rien ne soit prédit."""
    reponse, _ = poser(
        tmp_path,
        LES_DEUX,
        FLEURS,
        "SELECT * FROM releves WHERE id=1",
        capability=capacite,
    )
    assert reponse.plan is not None
    assert reponse.plan.capability == "fetch_then_predict"
    assert "Prédiction (iris) : setosa" in reponse.answer
    assert "Donnée réelle (species) : setosa" in reponse.answer


def test_la_prediction_seule_ne_change_pas(tmp_path: Path):
    reponse, llm = poser(
        tmp_path,
        "Prédis l'espèce de la fleur 1",
        FLEURS,
        "SELECT * FROM releves WHERE id=1",
        data_question="La fleur 1",
    )
    assert reponse.answer.startswith("Prédiction (iris) : setosa (probabilité ")
    assert "\n" not in reponse.answer
    assert "éelle" not in reponse.answer
    demande = llm.prompts_for(RETRIEVAL)[0]
    assert demande.startswith("La fleur 1\n")
    assert "species" not in demande.lower()


def test_la_donnee_seule_ne_change_pas(tmp_path: Path):
    reponse, _ = poser(
        tmp_path,
        "Quelle est l'espèce de la fleur 1 ?",
        FLEURS,
        "SELECT * FROM releves",
        capability="query",
    )
    assert reponse.plan is not None
    assert reponse.plan.capability == "query"
    assert "Prédiction" not in reponse.answer
    assert len(json.loads(reponse.artifacts[0].data)["rows"]) == 2


def test_une_figure_demandee_reste_une_analyse(tmp_path: Path):
    """« Trace… » veut du code : la prédiction ligne à ligne ne rendrait pas la figure."""
    question = "Trace l'espèce réelle et l'espèce prédite de chaque fleur."
    assert demande_les_deux(question)
    assert demande_du_code(question)
    assert not demande_du_code(LES_DEUX)

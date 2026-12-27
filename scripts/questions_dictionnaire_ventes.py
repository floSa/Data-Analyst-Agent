# ruff: noqa: E501 — une question et son oracle se lisent mieux sur une ligne
"""Dictionnaire de ``ventes``, ancien contre nouveau : soixante-quatre questions neuves.

``SOMMES`` : euros et unités, annulées écartées ; six demandent aussi un comptage. ``TEMOINS`` : des
comptages, où aucune commande ne s'écarte sauf si la question nomme un statut. Aucune question ne
rappelle la règle : c'est au dictionnaire de la donner.

    uv run python scripts/questions_dictionnaire_ventes.py --oracles   # les valeurs, et le piège
    uv run python scripts/questions_dictionnaire_ventes.py --jeu sommes --tirages 1 --json sortie.json
"""

from __future__ import annotations

import json
import sys
from contextlib import closing
from pathlib import Path

import mesure_questions_en_etapes as etapes

from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source

_H = "o.statut <> 'ANN'"
_C = "commandes o JOIN clients c USING (client_id)"
_L = f"lignes_commande l JOIN {_C.replace('commandes o', 'commandes o USING (commande_id)', 1)} JOIN produits p USING (produit_id)"
_CA, _CAL, _U, _PM = "sum(o.montant_total_eur)", "sum(l.montant_ligne_eur)", "sum(l.quantite)", "avg(o.montant_total_eur)"  # fmt: skip
_2 = "Arrondis à deux décimales."
_1 = "Arrondis à une décimale."


def _mois(debut: int, fin: int) -> str:
    return f"extract(month FROM o.date_commande) BETWEEN {debut} AND {fin}"


def _avec(condition: str) -> str:
    """Les commandes dont une ligne au moins remplit la condition, chacune une fois."""
    return f"EXISTS (SELECT 1 FROM lignes_commande x JOIN produits p USING (produit_id) WHERE x.commande_id = o.commande_id AND {condition})"


def _n_lignes(condition: str) -> str:
    return f"(SELECT count(*) FROM lignes_commande x WHERE x.commande_id = o.commande_id) {condition}"  # fmt: skip


def _s(mesure: str, lignes: str, condition: str = "true", filtre: str = _H) -> str:
    return f"SELECT {mesure} FROM {lignes} WHERE {condition} AND {filtre}"


def _n(lignes: str, condition: str = "true", quoi: str = "*") -> str:
    return _s(f"count({quoi})", lignes, condition, "true")


def _part(condition: str, mesure: str = "1") -> str:
    return f"100.0 * sum(CASE WHEN {condition} THEN {mesure} ELSE 0 END) / sum({mesure})"


SOMMES = (
    # Au niveau du produit : il faut joindre ``commandes`` pour écarter les annulées.
    ("gravel-t2", "Quel chiffre d'affaires le Gravel Grand Raid a-t-il fait d'avril à juin 2025 ?", _s(_CAL, _L, f"p.libelle = 'Gravel Grand Raid' AND {_mois(4, 6)}")),
    ("vtt-grossistes", "Combien d'unités de la famille tout-terrain avons-nous vendues aux grossistes ?", _s(_U, _L, "p.famille = 'tout-terrain' AND c.canal = 'grossiste'")),
    ("ville-en-ligne", "Quel chiffre d'affaires la famille ville fait-elle sur le canal en ligne ?", _s(_CAL, _L, "p.famille = 'ville' AND c.canal = 'en ligne'")),
    ("part-ca-route", f"Quelle part du chiffre d'affaires vient de la famille route, en pourcentage ? {_2}", _s(_part("p.famille = 'route'", "l.montant_ligne_eur"), _L)),
    ("sacoche-s1", "Combien de Sacoches Besace avons-nous vendues au premier semestre 2025 ?", _s(_U, _L, f"p.libelle = 'Sacoche Besace' AND {_mois(1, 6)}")),
    ("casque-magasins", "Quel chiffre d'affaires avons-nous fait avec le Casque Coquille dans le canal magasin ?", _s(_CAL, _L, "p.libelle = 'Casque Coquille' AND c.canal = 'magasin'")),
    ("unites-mars", "Combien d'unités avons-nous vendues en mars 2025, tous produits confondus ?", _s(_U, _L, _mois(3, 3))),
    ("charrette-magasins", "Combien a rapporté le Vélo cargo Charrette dans le canal magasin, en euros ?", _s(_CAL, _L, "p.libelle = 'Vélo cargo Charrette' AND c.canal = 'magasin'")),
    ("part-unites-grossistes", f"Parmi les unités vendues, quel pourcentage est parti chez les grossistes ? {_1}", _s(_part("c.canal = 'grossiste'", "l.quantite"), _L)),
    ("route-magasins-s1", "Quelle recette la famille route a-t-elle dégagée en magasin de janvier à juin 2025 ?", _s(_CAL, _L, f"p.famille = 'route' AND c.canal = 'magasin' AND {_mois(1, 6)}")),
    ("antivol-par-ligne", f"Quand un client prend des Antivols Verrou, combien d'unités achète-t-il en moyenne par ligne de commande ? {_2}", _s("avg(l.quantite)", _L, "p.libelle = 'Antivol Verrou'")),
    ("velos-fevrier", "Combien de vélos avons-nous vendus en février 2025, accessoires non comptés ?", _s(_U, _L, f"p.famille <> 'accessoire' AND {_mois(2, 2)}")),
    ("ligne-utilitaire", f"Quel est le montant moyen d'une ligne de commande de la famille utilitaire ? {_2}", _s("avg(l.montant_ligne_eur)", _L, "p.famille = 'utilitaire'")),
    # Au niveau de la commande.
    ("ca-derailleur", "Combien Le Dérailleur nous a-t-il rapporté en 2025, en euros ?", _s(_CA, _C, "c.raison_sociale = 'Le Dérailleur'")),
    ("ca-en-ligne-t3", "Quel chiffre d'affaires le canal en ligne a-t-il réalisé de juillet à septembre 2025 ?", _s(_CA, _C, f"c.canal = 'en ligne' AND {_mois(7, 9)}")),
    ("ca-juin", "Quelle recette avons-nous faite en juin 2025 ?", _s(_CA, _C, _mois(6, 6))),
    ("panier-grossistes", f"Quel est le panier moyen de nos grossistes ? {_2}", _s(_PM, _C, "c.canal = 'grossiste'")),
    ("panier-pedalier", f"Quel est le panier moyen de pedalier-online.fr ? {_2}", _s(_PM, _C, "c.raison_sociale = 'pedalier-online.fr'")),
    ("panier-fevrier", f"À combien s'élevait le panier moyen en février 2025 ? {_2}", _s(_PM, _C, _mois(2, 2))),
    ("part-ca-magasins", f"Quel pourcentage du chiffre d'affaires passe par les magasins ? {_1}", _s(_part("c.canal = 'magasin'", "o.montant_total_eur"), _C)),
    ("ca-lyon-s2", "Combien nos clients de Lyon nous ont-ils rapporté au second semestre 2025, en euros ?", _s(_CA, _C, f"c.ville = 'Lyon' AND {_mois(7, 12)}")),
    # Le montant des commandes choisies par ce qu'elles contiennent.
    ("montant-avec-casque", f"Quel est le montant total moyen des commandes où figure un Casque Coquille ? {_2}", _s(_PM, _C, _avec("p.libelle = 'Casque Coquille'"))),
    ("montant-avec-ville", f"En moyenne, à combien se monte une commande qui comprend un vélo de la famille ville ? {_2}", _s(_PM, _C, _avec("p.famille = 'ville'"))),
    ("cumul-avec-origami", "Combien pèsent au total, en euros, les commandes entières qui comprennent un Vélo pliant Origami ?", _s(_CA, _C, _avec("p.libelle = 'Vélo pliant Origami'"))),
    ("panier-accessoire-en-ligne", f"Sur le canal en ligne, quel est le panier moyen des commandes avec au moins un accessoire ? {_2}", _s(_PM, _C, "c.canal = 'en ligne' AND " + _avec("p.famille = 'accessoire'"))),
    ("panier-trois-lignes", f"Quel est le panier moyen des commandes d'au moins trois lignes ? {_2}", _s(_PM, _C, _n_lignes(">= 3"))),
    ("panier-une-ligne", f"Quel est le panier moyen des commandes d'une seule ligne ? {_2}", _s(_PM, _C, _n_lignes("= 1"))),
    ("panier-sans-accessoire", f"Quel est le montant moyen d'une commande qui ne comprend aucun accessoire ? {_2}", _s(_PM, _C, "NOT " + _avec("p.famille = 'accessoire'"))),
    ("cumul-avec-vel03", "Quel est le montant cumulé des commandes entières où apparaît le produit VEL-03 ?", _s(_CA, _C, _avec("p.code_produit = 'VEL-03'"))),
    ("montant-antivol-s2", f"Au second semestre 2025, quel était le montant total moyen des commandes comprenant un Antivol Verrou ? {_2}", _s(_PM, _C, f"{_mois(7, 12)} AND " + _avec("p.libelle = 'Antivol Verrou'"))),
    # Un comptage et un montant dans la même question : le filtre ne vaut que pour le second.
    ("rennes-les-deux", "Combien de commandes Roue Libre Rennes a-t-il passées, et pour quel chiffre d'affaires ?", (_n(_C, "c.raison_sociale = 'Roue Libre Rennes'"), _s(_CA, _C, "c.raison_sociale = 'Roue Libre Rennes'"))),
    ("avril-les-deux", f"En avril 2025, combien de commandes avons-nous reçues, et quel était le panier moyen ? {_2}", (_n(_C, _mois(4, 4)), _s(_PM, _C, _mois(4, 4)))),
    ("echappee-les-deux", f"Combien de commandes comprennent un Vélo de route Échappée, et quel est leur montant moyen ? {_2}", (_n(_C, _avec("p.libelle = 'Vélo de route Échappée'")), _s(_PM, _C, _avec("p.libelle = 'Vélo de route Échappée'")))),
    ("en-ligne-les-deux", "Combien de commandes sont arrivées par le canal en ligne, et quel chiffre d'affaires représentent-elles ?", (_n(_C, "c.canal = 'en ligne'"), _s(_CA, _C, "c.canal = 'en ligne'"))),
    ("magasins-t1-les-deux", f"De janvier à mars 2025, combien de commandes les magasins ont-ils passées, et avec quel panier moyen ? {_2}", (_n(_C, f"c.canal = 'magasin' AND {_mois(1, 3)}"), _s(_PM, _C, f"c.canal = 'magasin' AND {_mois(1, 3)}"))),
    ("charrette-les-deux", f"Combien de commandes comprennent un Vélo cargo Charrette, et quel est leur montant moyen ? {_2}", (_n(_C, _avec("p.libelle = 'Vélo cargo Charrette'")), _s(_PM, _C, _avec("p.libelle = 'Vélo cargo Charrette'")))),
)  # fmt: skip
TEMOINS = (
    ("n-mai", "Combien de commandes avons-nous reçues en mai 2025 ?", _n(_C, _mois(5, 5))),
    ("n-grossistes", "Combien de commandes nos grossistes ont-ils passées ?", _n(_C, "c.canal = 'grossiste'")),
    ("n-pedalier", "Combien de commandes pedalier-online.fr a-t-il passées ?", _n(_C, "c.raison_sociale = 'pedalier-online.fr'")),
    ("n-lignes-fevrier", "Combien de lignes de commande ont été enregistrées en février 2025 ?", _n(_L, _mois(2, 2))),
    ("n-lignes-accessoires", "Combien de lignes de commande portent sur un accessoire ?", _n(_L, "p.famille = 'accessoire'")),
    ("n-avec-casque", "Combien de commandes comprennent un Casque Coquille ?", _n(_C, _avec("p.libelle = 'Casque Coquille'"))),
    ("n-ville-magasins", "Dans le canal magasin, combien de commandes comprennent un vélo de la famille ville ?", _n(_C, "c.canal = 'magasin' AND " + _avec("p.famille = 'ville'"))),
    ("n-plus-20000", "Combien de commandes dépassent 20 000 euros ?", _n(_C, "o.montant_total_eur > 20000")),
    ("n-trois-lignes", "Combien de commandes ont au moins trois lignes ?", _n(_C, _n_lignes(">= 3"))),
    ("part-en-ligne", f"Quel pourcentage des commandes arrive par le canal en ligne ? {_1}", _s(_part("c.canal = 'en ligne'"), _C, filtre="true")),
    ("part-avec-route", f"Quel pourcentage des commandes comprend un vélo de la famille route ? {_1}", _s(_part(_avec("p.famille = 'route'")), _C, filtre="true")),
    ("clients-janvier", "Combien de clients ont passé commande en janvier 2025 ?", _n(_C, _mois(1, 1), "DISTINCT o.client_id")),
    ("clients-charrette", "Combien de clients ont commandé un Vélo cargo Charrette ?", _n(_L, "p.libelle = 'Vélo cargo Charrette'", "DISTINCT o.client_id")),
    ("n-annulees-s2", "Combien de commandes ont été annulées au second semestre 2025 ?", _n(_C, f"o.statut = 'ANN' AND {_mois(7, 12)}")),
    ("n-livrees-magasins", "Combien de commandes du canal magasin ont été livrées ?", _n(_C, "o.statut = 'LIV' AND c.canal = 'magasin'")),
    ("n-expediees-grossistes", "Combien de commandes de grossistes sont expédiées mais pas encore livrées ?", _n(_C, "o.statut = 'EXP' AND c.canal = 'grossiste'")),
    ("part-annulees-magasins", f"Quel pourcentage des commandes du canal magasin a été annulé ? {_1}", _s(_part("o.statut = 'ANN'"), _C, "c.canal = 'magasin'", "true")),
    ("lignes-par-commande-magasins", f"Combien de lignes compte en moyenne une commande du canal magasin ? {_2}", _s("1.0 * count(*) / count(DISTINCT o.commande_id)", _L, "c.canal = 'magasin'", "true")),
    ("n-mois-record", "Combien de commandes avons-nous reçues le mois où il y en a eu le plus ?", "SELECT max(n) FROM (SELECT count(*) n FROM commandes o GROUP BY extract(month FROM o.date_commande)) m"),
    ("n-nantes", "Combien de commandes viennent de clients nantais ?", _n(_C, "c.ville = 'Nantes'")),
    ("clients-plus-de-dix", "Combien de clients ont passé plus de dix commandes ?", "SELECT count(*) FROM (SELECT 1 FROM commandes o GROUP BY o.client_id HAVING count(*) > 10) m"),
    ("n-sans-accessoire", "Combien de commandes ne comprennent aucun accessoire ?", _n(_C, "NOT " + _avec("p.famille = 'accessoire'"))),
    ("n-moins-1000", "Combien de commandes font moins de 1 000 euros ?", _n(_C, "o.montant_total_eur < 1000")),
    ("produits-septembre", "Combien de produits différents ont été commandés en septembre 2025 ?", _n(_L, _mois(9, 9), "DISTINCT l.produit_id")),
    ("n-lignes-cinq", "Combien de lignes de commande portent sur au moins cinq unités ?", _n(_L, "l.quantite >= 5")),
    ("n-bons-aout", "Combien de bons de commande sont arrivés en août 2025 ?", _n(_C, _mois(8, 8))),
    ("n-dossiers-t3", "Combien de dossiers de vente les magasins ont-ils ouverts de juillet à septembre 2025 ?", _n(_C, f"c.canal = 'magasin' AND {_mois(7, 9)}")),
    ("n-affaires-lyon", "Combien d'affaires avons-nous conclues avec des clients lyonnais, au sens des commandes reçues ?", _n(_C, "c.ville = 'Lyon'")),
)  # fmt: skip
LOTS = {"sommes": SOMMES, "temoins": TEMOINS}

# Relevées avec ``--oracles`` : la valeur juste, puis celle qu'on trouve en se trompant de filtre.
_FICHIER = Path(__file__).with_suffix(".json")
VALEURS: dict[str, list[list[float]]] = (
    json.loads(_FICHIER.read_text(encoding="utf-8")) if _FICHIER.exists() else {}
)


def _question(cle: str, message: str) -> etapes.Question:
    justes = VALEURS.get(cle, [[0]])[0]
    return etapes.Question(
        cle, "ventes", message, " et ".join(f"{v:.10g}" for v in justes), tuple(justes)
    )


etapes.JEUX = {nom: tuple(_question(q[0], q[1]) for q in lot) for nom, lot in LOTS.items()}


def relever_les_oracles() -> None:
    declarees = load_catalog(Path("sources/metier/catalogue.yaml"))
    lues = {}
    with closing(open_source(declarees.get("ventes"))) as base:

        def lire(sql: str) -> float:
            return round(float(base.run(sql, max_rows=2).rows[0][0] or 0), 2)

        for nom, lot in LOTS.items():
            for cle, _, oracle in lot:
                requetes = oracle if isinstance(oracle, tuple) else (oracle,)
                if nom == "sommes":
                    pieges = [q.replace(_H, "true") for q in requetes]
                else:  # le comptage qui écarte les annulées sans qu'on le demande
                    pieges = [
                        q.replace("commandes o", f"(SELECT * FROM commandes o WHERE {_H}) o", 1)
                        for q in requetes
                    ]
                lues[cle] = [[lire(q) for q in requetes], [lire(q) for q in pieges]]
    print("{\n" + ",\n".join(f"{json.dumps(c)}: {json.dumps(v)}" for c, v in lues.items()) + "\n}")


if __name__ == "__main__":
    if "--oracles" in sys.argv:
        relever_les_oracles()
    else:
        etapes.main()

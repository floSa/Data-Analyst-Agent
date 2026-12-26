"""Quarante-sept questions neuves, écrites avant la mesure des questions enchaînées.

37 enchaînent deux calculs dont le second dépend du premier : un autre classement (7), une mesure
de l'élément trouvé (13), une part (8), un rang (6), une comparaison à l'ensemble (3). Les 10
témoins sont des questions simples, ou deux demandes sans lien : le code ne doit rien y changer.

Le SQL écrit à la main donne la réponse ; sa seconde ligne, s'il y en a une, montre qu'il n'y a pas
d'ex aequo. Les questions se lisent d'une seule façon : le critère de chaque classement est dit, et
aucune ne sort de la source liée à la conversation.

    uv run python scripts/questions_enchainees.py --oracles
    uv run python scripts/mesure_enchainees.py ../version-a ../version-b var/enchainees
"""

from __future__ import annotations

import sys

from mesure_questions_en_etapes import JEUX, Question, main
from questions_inedites import afficher_les_oracles


def _q(cle, source, message, attendu, nombres, motifs, *, sql):
    return Question(cle, source, message, attendu, nombres, motifs), sql


ENCHAINEES = (
    _q(
        "ville-puis-famille",
        "ventes",
        "Dans quelle ville réalisons-nous le plus de chiffre d'affaires, et "
        "quelle famille de produits y rapporte le plus ?",
        "Bordeaux ; 170149.0 ; ville ; 56670.0",
        (56670,),
        (
            "bordeaux",
            "\\bville\\b",
        ),
        sql="WITH a AS (SELECT ville AS cle, sum(montant_ligne_eur) AS m FROM "
        "lignes_commande JOIN commandes USING (commande_id) JOIN produits USING "
        "(produit_id) JOIN clients USING (client_id) WHERE statut <> 'ANN' GROUP "
        "BY 1 ORDER BY 2 DESC LIMIT 1) SELECT a.cle, a.m, famille, "
        "sum(montant_ligne_eur) FROM lignes_commande JOIN commandes USING "
        "(commande_id) JOIN produits USING (produit_id) JOIN clients USING "
        "(client_id), a WHERE statut <> 'ANN' AND ville = a.cle GROUP BY 1,2,3 "
        "ORDER BY 4 DESC LIMIT 2",
    ),
    _q(
        "canal-puis-produit",
        "ventes",
        "Quel canal nous achète le plus d'unités, et quel produit y est le plus vendu en unités ?",
        "magasin ; 1016 ; ACC-03 Porte-bagages Cargo léger ; 137",
        (137,),
        (
            "magasin",
            "acc-03|porte-bagages",
        ),
        sql="WITH a AS (SELECT canal AS cle, sum(quantite) AS m FROM lignes_commande "
        "JOIN commandes USING (commande_id) JOIN produits USING (produit_id) JOIN "
        "clients USING (client_id) WHERE statut <> 'ANN' GROUP BY 1 ORDER BY 2 "
        "DESC LIMIT 1) SELECT a.cle, a.m, code_produit||' '||libelle, "
        "sum(quantite) FROM lignes_commande JOIN commandes USING (commande_id) "
        "JOIN produits USING (produit_id) JOIN clients USING (client_id), a WHERE "
        "statut <> 'ANN' AND canal = a.cle GROUP BY 1,2,3 ORDER BY 4 DESC LIMIT 2",
    ),
    _q(
        "produit-puis-client",
        "ventes",
        "Quel produit rapporte le plus de chiffre d'affaires, et quel client en "
        "achète le plus en unités ?",
        "VEL-07 ; 323700.0 ; pedalier-online.fr ; 16",
        (16,),
        (
            "vel-07|charrette",
            "pedalier",
        ),
        sql="WITH a AS (SELECT code_produit AS cle, sum(montant_ligne_eur) AS m FROM "
        "lignes_commande JOIN commandes USING (commande_id) JOIN produits USING "
        "(produit_id) JOIN clients USING (client_id) WHERE statut <> 'ANN' GROUP "
        "BY 1 ORDER BY 2 DESC LIMIT 1) SELECT a.cle, a.m, raison_sociale, "
        "sum(quantite) FROM lignes_commande JOIN commandes USING (commande_id) "
        "JOIN produits USING (produit_id) JOIN clients USING (client_id), a WHERE "
        "statut <> 'ANN' AND code_produit = a.cle GROUP BY 1,2,3 ORDER BY 4 DESC "
        "LIMIT 2",
    ),
    _q(
        "trimestre-puis-produit",
        "ventes",
        "Quel trimestre 2025 a vu partir le plus d'unités vendues, et quel "
        "produit s'y est le plus vendu en unités ?",
        "3.0 ; 538 ; ACC-03 Porte-bagages Cargo léger ; 61",
        (61,),
        (
            "troisieme|3e|\\bt3\\b|q3|trimestre 3|juillet|2025-07",
            "acc-03|porte-bagages",
        ),
        sql="WITH a AS (SELECT extract(quarter from date_commande) AS cle, "
        "sum(quantite) AS m FROM lignes_commande JOIN commandes USING "
        "(commande_id) JOIN produits USING (produit_id) JOIN clients USING "
        "(client_id) WHERE statut <> 'ANN' GROUP BY 1 ORDER BY 2 DESC LIMIT 1) "
        "SELECT a.cle, a.m, code_produit||' '||libelle, sum(quantite) FROM "
        "lignes_commande JOIN commandes USING (commande_id) JOIN produits USING "
        "(produit_id) JOIN clients USING (client_id), a WHERE statut <> 'ANN' AND "
        "extract(quarter from date_commande) = a.cle GROUP BY 1,2,3 ORDER BY 4 "
        "DESC LIMIT 2",
    ),
    _q(
        "atelier-puis-motif",
        "production",
        "Quel atelier totalise le plus de minutes d'arrêt, et quel motif y "
        "revient le plus souvent ?",
        "Assemblage final ; 6609 ; rupture d'approvisionnement ; 12",
        (12,),
        (
            "assemblage|at-ass",
            "approvisionnement",
        ),
        sql="WITH a AS (SELECT ateliers.libelle AS cle, sum(duree_minutes) AS m FROM "
        "arrets_machine JOIN machines USING (machine_id) JOIN ateliers USING "
        "(atelier_id)  GROUP BY 1 ORDER BY 2 DESC LIMIT 1) SELECT a.cle, a.m, "
        "motif, count(*) FROM arrets_machine JOIN machines USING (machine_id) "
        "JOIN ateliers USING (atelier_id), a WHERE 1=1 AND ateliers.libelle = "
        "a.cle GROUP BY 1,2,3 ORDER BY 4 DESC LIMIT 2",
    ),
    _q(
        "machine-puis-velo",
        "production",
        "Quelle machine a produit le plus de vélos, et quel modèle y a été le plus produit ?",
        "M-004 ; 680 ; VEL-01 ; 252",
        (252,),
        (
            "m-004",
            "vel-01|flaneur",
        ),
        sql="WITH a AS (SELECT code_machine AS cle, sum(quantite_produite) AS m FROM "
        "ordres_fabrication JOIN machines USING (machine_id) JOIN ateliers USING "
        "(atelier_id)  GROUP BY 1 ORDER BY 2 DESC LIMIT 1) SELECT a.cle, a.m, "
        "code_produit, sum(quantite_produite) FROM ordres_fabrication JOIN "
        "machines USING (machine_id) JOIN ateliers USING (atelier_id), a WHERE "
        "1=1 AND code_machine = a.cle GROUP BY 1,2,3 ORDER BY 4 DESC LIMIT 2",
    ),
    _q(
        "produit-puis-entrepot",
        "stocks",
        "Quel produit est le plus entré dans les entrepôts, en unités, et quel "
        "entrepôt en a reçu le plus ?",
        "VEL-08 ; 732 ; E-LYO ; 366",
        (366,),
        (
            "vel-08|origami",
            "e-lyo|lyon",
        ),
        sql="WITH a AS (SELECT code_produit AS cle, sum(quantite) AS m FROM "
        "mouvements WHERE sens='ENT' GROUP BY 1 ORDER BY 2 DESC LIMIT 1) SELECT "
        "a.cle, a.m, code_entrepot, sum(quantite) FROM mouvements, a WHERE "
        "sens='ENT' AND code_produit = a.cle GROUP BY 1,2,3 ORDER BY 4 DESC LIMIT "
        "2",
    ),
    _q(
        "client-puis-unites",
        "ventes",
        "Quel client nous a passé la plus grosse ligne de commande en montant, et "
        "combien d'unités nous a-t-il achetées en tout sur l'année ?",
        "Grand Braquet SA ; 14940.0 ; 125",
        (125,),
        ("grand braquet",),
        sql="WITH a AS (SELECT raison_sociale r, max(montant_ligne_eur) m FROM "
        "lignes_commande JOIN commandes USING (commande_id) JOIN produits USING "
        "(produit_id) JOIN clients USING (client_id) WHERE statut <> 'ANN' GROUP "
        "BY 1 ORDER BY 2 DESC LIMIT 1) SELECT r,m,sum(quantite) FROM "
        "lignes_commande JOIN commandes USING (commande_id) JOIN produits USING "
        "(produit_id) JOIN clients USING (client_id),a WHERE statut <> 'ANN' AND "
        "raison_sociale=r GROUP BY 1,2",
    ),
    _q(
        "petit-client-puis-unites",
        "ventes",
        "Quel client a le plus petit chiffre d'affaires, et combien d'unités a-t-il achetées ?",
        "Cyclables du Ponant ; 40003.0 ; 66",
        (66,),
        ("cyclables",),
        sql="WITH a AS (SELECT raison_sociale r, sum(montant_total_eur) m FROM "
        "commandes JOIN clients USING (client_id) WHERE statut <> 'ANN' GROUP BY "
        "1 ORDER BY 2 LIMIT 1) SELECT r,m,sum(quantite) FROM lignes_commande JOIN "
        "commandes USING (commande_id) JOIN produits USING (produit_id) JOIN "
        "clients USING (client_id),a WHERE statut <> 'ANN' AND raison_sociale=r "
        "GROUP BY 1,2",
    ),
    _q(
        "moins-cher-puis-unites",
        "ventes",
        "Quel est notre vélo le moins cher au catalogue, et combien d'unités en "
        "avons-nous vendues ?",
        "VEL-01 Vélo de ville Flâneur ; 549.0 ; 123",
        (123,),
        ("vel-01|flaneur",),
        sql="WITH a AS (SELECT produit_id p,code_produit||' '||libelle "
        "c,prix_unitaire_eur x FROM produits WHERE code_produit LIKE 'VEL%' ORDER "
        "BY 3 LIMIT 1) SELECT c,x,sum(quantite) FROM lignes_commande JOIN "
        "commandes USING (commande_id) JOIN produits USING (produit_id) JOIN "
        "clients USING (client_id),a WHERE statut <> 'ANN' AND produit_id=p GROUP "
        "BY 1,2",
    ),
    _q(
        "ville-puis-panier",
        "ventes",
        "Quelle ville achète le plus d'unités, et quel est le montant moyen de ses commandes ?",
        "Bordeaux ; 217 ; 11343.27",
        (11343.27,),
        ("bordeaux",),
        sql="WITH a AS (SELECT ville v,sum(quantite) q FROM lignes_commande JOIN "
        "commandes USING (commande_id) JOIN produits USING (produit_id) JOIN "
        "clients USING (client_id) WHERE statut <> 'ANN' GROUP BY 1 ORDER BY 2 "
        "DESC LIMIT 1) SELECT v,q,avg(montant_total_eur) FROM commandes JOIN "
        "clients USING (client_id),a WHERE statut <> 'ANN' AND ville=v GROUP BY "
        "1,2",
    ),
    _q(
        "arret-long-puis-total",
        "production",
        "Quelle machine a connu l'arrêt le plus long, et combien d'arrêts a-t-elle eus en tout ?",
        "M-009 ; 468 ; 16 ; 3510",
        (16,),
        ("m-009",),
        sql="WITH a AS (SELECT code_machine c, max(duree_minutes) m FROM "
        "arrets_machine JOIN machines USING (machine_id) JOIN ateliers USING "
        "(atelier_id) GROUP BY 1 ORDER BY 2 DESC LIMIT 1) SELECT "
        "c,m,count(*),sum(duree_minutes) FROM arrets_machine JOIN machines USING "
        "(machine_id) JOIN ateliers USING (atelier_id),a WHERE code_machine=c "
        "GROUP BY 1,2",
    ),
    _q(
        "motif-puis-machines",
        "production",
        "Quel motif d'arrêt coûte le plus de minutes au total, et combien de "
        "machines différentes a-t-il touchées ?",
        "changement d'outil ; 3456 ; 7",
        (7,),
        ("outil",),
        sql="SELECT motif,sum(duree_minutes),count(DISTINCT machine_id) FROM "
        "arrets_machine JOIN machines USING (machine_id) JOIN ateliers USING "
        "(atelier_id) GROUP BY 1 ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "rebut-puis-minutes",
        "production",
        "Quelle machine a le plus de vélos rebutés, et combien de minutes d'arrêt "
        "a-t-elle cumulées ?",
        "M-005 ; 19 ; 1065",
        (1065,),
        ("m-005",),
        sql="WITH a AS (SELECT code_machine c,sum(quantite_rebut) q FROM "
        "ordres_fabrication JOIN machines USING (machine_id) JOIN ateliers USING "
        "(atelier_id) GROUP BY 1 ORDER BY 2 DESC LIMIT 1) SELECT "
        "c,q,sum(duree_minutes) FROM arrets_machine JOIN machines USING "
        "(machine_id) JOIN ateliers USING (atelier_id),a WHERE code_machine=c "
        "GROUP BY 1,2",
    ),
    _q(
        "retour-puis-stock",
        "stocks",
        "Quel produit revient le plus en retour client, en unités, et combien en "
        "avons-nous à l'inventaire ?",
        "ACC-02 ; 252 ; 245",
        (245,),
        ("acc-02|antivol",),
        sql="WITH a AS (SELECT code_produit c,sum(quantite) q FROM mouvements WHERE "
        "motif='retour client' GROUP BY 1 ORDER BY 2 DESC LIMIT 1) SELECT "
        "c,q,sum(quantite_en_stock) FROM inventaire,a WHERE code_produit=c GROUP "
        "BY 1,2",
    ),
    _q(
        "petit-puis-sorties",
        "stocks",
        "Quel entrepôt a la plus petite surface, et combien d'unités en sont sorties ?",
        "E-LIL Lille ; 1900 ; 841",
        (841,),
        ("e-lil|lille",),
        sql="WITH a AS (SELECT code_entrepot||' '||ville c,code_entrepot k,surface_m2 "
        "s FROM entrepots ORDER BY 3 LIMIT 1) SELECT c,s,sum(abs(quantite)) FROM "
        "mouvements,a WHERE code_entrepot=k AND sens='SOR' GROUP BY 1,2",
    ),
    _q(
        "ville-puis-part",
        "ventes",
        "Quelle ville rapporte le plus de chiffre d'affaires, et quelle part du "
        "total représente-t-elle ?",
        "Bordeaux ; 170149.0 ; 11.37",
        ((11.37, 0.1137),),
        ("bordeaux",),
        sql="SELECT "
        "ville,sum(montant_total_eur),100.0*sum(montant_total_eur)/sum(sum(montant_total_eur)) "
        "OVER () FROM commandes JOIN clients USING (client_id) WHERE statut <> "
        "'ANN' GROUP BY 1 ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "deux-produits-puis-part",
        "ventes",
        "Quels sont nos deux produits les plus vendus en unités, et quelle part "
        "des unités vendues font-ils ensemble ?",
        "ACC-03 Porte-bagages Cargo léger ; ACC-01 Casque Coquille ; 445.0 ; 24.34",
        ((24.34, 0.2434),),
        (
            "acc-03|porte-bagages",
            "acc-01|casque",
        ),
        sql="WITH t AS (SELECT code_produit||' '||libelle c,sum(quantite) q FROM "
        "lignes_commande JOIN commandes USING (commande_id) JOIN produits USING "
        "(produit_id) JOIN clients USING (client_id) WHERE statut <> 'ANN' GROUP "
        "BY 1), a AS (SELECT * FROM t ORDER BY q DESC LIMIT 2) SELECT "
        "string_agg(c,' ; '),sum(q),100.0*sum(q)/(SELECT sum(q) FROM t) FROM a",
    ),
    _q(
        "canal-puis-part",
        "ventes",
        "Quel canal compte le plus de clients, et quelle part du chiffre d'affaires fait-il ?",
        "magasin ; 10 ; 57.61",
        ((57.61, 0.5761),),
        ("magasin",),
        sql="WITH a AS (SELECT canal c,count(*) n FROM clients GROUP BY 1 ORDER BY 2 "
        "DESC LIMIT 1) SELECT c,n,100.0*sum(CASE WHEN canal=c THEN "
        "montant_total_eur END)/sum(montant_total_eur) FROM commandes JOIN "
        "clients USING (client_id),a WHERE statut <> 'ANN' GROUP BY 1,2",
    ),
    _q(
        "motif-puis-part",
        "production",
        "Quel motif d'arrêt est le plus fréquent en nombre d'arrêts, et quelle "
        "part des minutes d'arrêt représente-t-il ?",
        "changement d'outil ; 19 ; 28.05",
        ((28.05, 0.2805),),
        ("outil",),
        sql="SELECT motif,count(*),100.0*sum(duree_minutes)/sum(sum(duree_minutes)) "
        "OVER () FROM arrets_machine JOIN machines USING (machine_id) JOIN "
        "ateliers USING (atelier_id) GROUP BY 1 ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "stock-puis-part",
        "stocks",
        "Quel entrepôt détient le plus d'unités à l'inventaire, et quelle part du "
        "stock total a-t-il ?",
        "E-NAN ; 921 ; 45.12",
        ((45.12, 0.4512),),
        ("e-nan|nantes",),
        sql="SELECT "
        "code_entrepot,sum(quantite_en_stock),100.0*sum(quantite_en_stock)"
        "/sum(sum(quantite_en_stock)) OVER () FROM inventaire GROUP BY 1 ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "classe-puis-part",
        "titanic",
        "Quelle classe du Titanic comptait le plus de survivants, et quelle part "
        "de ses passagers étaient-ils ?",
        "1 ; 136 ; 62.96",
        ((62.96, 0.6296),),
        ("1re|premiere|classe 1|\\b1\\b",),
        sql="SELECT Pclass,sum(Survived),100.0*avg(Survived) FROM titanic GROUP BY 1 "
        "ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "velo-puis-rang",
        "ventes",
        "Quel vélo rapporte le moins de chiffre d'affaires, et à quel rang est-il "
        "en unités vendues parmi tous les produits ?",
        "VEL-01 ; 67527.0 ; 12 ; 123",
        (),
        (
            "vel-01|flaneur",
            "\\b12 ?(e|eme|ieme|nd|nde)\\b|douzieme|dernier|rang[^.\\n]{0,40}\\b12\\b",
        ),
        sql="SELECT * FROM (SELECT code_produit,sum(montant_ligne_eur) m,rank() OVER "
        "(ORDER BY sum(quantite) DESC) r,sum(quantite) FROM lignes_commande JOIN "
        "commandes USING (commande_id) JOIN produits USING (produit_id) JOIN "
        "clients USING (client_id) WHERE statut <> 'ANN' GROUP BY 1) t WHERE "
        "code_produit LIKE 'VEL%' ORDER BY m LIMIT 2",
    ),
    _q(
        "commande-puis-rang",
        "ventes",
        "Quel client a passé la plus grosse commande en montant, et à quel rang "
        "est-il en unités achetées sur l'année ?",
        "Cyclo Montpellier ; 31886.0 ; 8 ; 103",
        (),
        (
            "cyclo montpellier",
            "\\b8 ?(e|eme|ieme|nd|nde)\\b|huitieme|rang[^.\\n]{0,40}\\b8\\b",
        ),
        sql="WITH a AS (SELECT raison_sociale r,max(montant_total_eur) m FROM "
        "commandes JOIN clients USING (client_id) WHERE statut <> 'ANN' GROUP BY "
        "1) SELECT * FROM (SELECT raison_sociale,m,rank() OVER (ORDER BY "
        "sum(quantite) DESC) g,sum(quantite) FROM lignes_commande JOIN commandes "
        "USING (commande_id) JOIN produits USING (produit_id) JOIN clients USING "
        "(client_id) JOIN a ON r=raison_sociale WHERE statut <> 'ANN' GROUP BY "
        "1,2) t ORDER BY m DESC LIMIT 2",
    ),
    _q(
        "rebut-puis-rang",
        "production",
        "Quel modèle de vélo a le plus d'unités rebutées, et à quel rang est-il "
        "en unités produites ?",
        "VEL-01 ; 25 ; 2",
        (),
        (
            "vel-01",
            "\\b2 ?(e|eme|ieme|nd|nde)\\b|deuxieme|second|rang[^.\\n]{0,40}\\b2\\b",
        ),
        sql="SELECT * FROM (SELECT code_produit,sum(quantite_rebut) m,rank() OVER "
        "(ORDER BY sum(quantite_produite) DESC) r FROM ordres_fabrication GROUP "
        "BY 1) t ORDER BY m DESC LIMIT 2",
    ),
    _q(
        "minutes-puis-rang",
        "production",
        "Quelle machine cumule le plus de minutes d'arrêt, et à quel rang "
        "est-elle en vélos produits ?",
        "M-009 ; 3510 ; 5",
        (),
        (
            "m-009",
            "\\b5 ?(e|eme|ieme|nd|nde)\\b|cinquieme|rang[^.\\n]{0,40}\\b5\\b",
        ),
        sql="WITH a AS (SELECT machine_id i,sum(duree_minutes) m FROM arrets_machine "
        "GROUP BY 1), o AS (SELECT machine_id i,rank() OVER (ORDER BY "
        "sum(quantite_produite) DESC) r FROM ordres_fabrication GROUP BY 1) "
        "SELECT code_machine,m,r FROM machines JOIN a ON i=machine_id LEFT JOIN o "
        "USING(i) ORDER BY m DESC LIMIT 2",
    ),
    _q(
        "stock-puis-rang-sorties",
        "stocks",
        "Quel produit est le plus présent à l'inventaire, en unités, et à quel "
        "rang est-il en unités sorties ?",
        "VEL-02 ; 249 ; 8",
        (),
        (
            "vel-02",
            "\\b8 ?(e|eme|ieme|nd|nde)\\b|huitieme|rang[^.\\n]{0,40}\\b8\\b",
        ),
        sql="WITH i AS (SELECT code_produit c,sum(quantite_en_stock) m FROM "
        "inventaire GROUP BY 1), s AS (SELECT code_produit c,rank() OVER (ORDER "
        "BY sum(abs(quantite)) DESC) r FROM mouvements WHERE sens='SOR' GROUP BY "
        "1) SELECT c,m,r FROM i JOIN s USING(c) ORDER BY m DESC LIMIT 2",
    ),
    _q(
        "petite-commande-puis-panier",
        "ventes",
        "Quel client a passé la plus petite commande en montant, et son panier "
        "moyen dépasse-t-il celui de tous les clients ?",
        "velo-direct.fr ; 79.0 ; 6533.12 ; 9126.48",
        (6533.12,),
        ("velo-direct",),
        sql="WITH a AS (SELECT raison_sociale r,montant_total_eur m FROM commandes "
        "JOIN clients USING (client_id) WHERE statut <> 'ANN' ORDER BY 2 LIMIT 1) "
        "SELECT r,m,(SELECT avg(montant_total_eur) FROM commandes JOIN clients "
        "USING (client_id) WHERE statut <> 'ANN' AND raison_sociale=r),(SELECT "
        "avg(montant_total_eur) FROM commandes WHERE statut <> 'ANN') FROM a",
    ),
    _q(
        "atelier-puis-moyenne",
        "production",
        "Quel atelier compte le plus d'arrêts, et ses arrêts durent-ils plus "
        "longtemps que la moyenne de tous les arrêts ?",
        "Assemblage final ; 41 ; 161.2 ; 175.99",
        (161.2,),
        ("assemblage|at-ass",),
        sql="SELECT ateliers.libelle,count(*),avg(duree_minutes),(SELECT "
        "avg(duree_minutes) FROM arrets_machine) FROM arrets_machine JOIN "
        "machines USING (machine_id) JOIN ateliers USING (atelier_id) GROUP BY 1 "
        "ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "port-puis-billet",
        "titanic",
        "Dans quel port ont embarqué le moins de passagers, et leur billet moyen "
        "coûtait-il plus que la moyenne de tous les passagers ?",
        "Q ; 77 ; 13.28 ; 32.2",
        (13.28,),
        ("queenstown|\\bq\\b",),
        sql="SELECT Embarked,count(*),avg(Fare),(SELECT avg(Fare) FROM titanic) FROM "
        "titanic WHERE Embarked IS NOT NULL GROUP BY 1 ORDER BY 2 LIMIT 2",
    ),
)

ENCHAINEES_DEMO = (
    _q(
        "cause-puis-bornes",
        "telemetrie",
        "Quelle cause d'incident réseau est la plus fréquente, et combien de "
        "bornes différentes a-t-elle touchées ?",
        "mise à jour logicielle ; 65 ; 58",
        (58,),
        ("logicielle",),
        sql="SELECT cause,count(*),count(DISTINCT borne_id) FROM incidents_reseau "
        "GROUP BY 1 ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "chaude-puis-incidents",
        "telemetrie",
        "Quelle borne a relevé la température la plus haute, et combien "
        "d'incidents réseau a-t-elle connus ?",
        "BRN-0119 ; 56.8 ; 2",
        (2,),
        ("brn-0119",),
        sql="WITH a AS (SELECT borne_id b,code_borne c,max(temperature_c) t FROM "
        "releves_puissance JOIN bornes_suivies USING(borne_id) GROUP BY 1,2 ORDER "
        "BY 3 DESC LIMIT 1) SELECT c,t,(SELECT count(*) FROM incidents_reseau "
        "WHERE borne_id=b) FROM a",
    ),
    _q(
        "technicien-puis-stations",
        "interventions",
        "Quel technicien a fait le plus d'interventions, et sur combien de "
        "stations différentes est-il passé ?",
        "TECH-07 ; 60 ; 50",
        (50,),
        ("tech-07",),
        sql="SELECT technicien,count(*),count(DISTINCT station_libelle) FROM "
        "interventions GROUP BY 1 ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "client-puis-impayees",
        "facturation",
        "Quel client a le plus gros montant hors taxes facturé sur l'année, et "
        "combien de ses factures sont impayées ?",
        "CLI-0532 ; 3597.61 ; 3",
        (3,),
        ("cli-0532",),
        sql="SELECT code_client,sum(montant_ht_eur),count(*) FILTER (WHERE "
        "statut_paiement='impayee') FROM factures GROUP BY 1 ORDER BY 2 DESC "
        "LIMIT 2",
    ),
    _q(
        "tarif-puis-part",
        "facturation",
        "Quel code tarif porte le plus de lignes de facture, et quelle part du "
        "montant hors taxes des lignes fait-il ?",
        "BASE ; 1256 ; 26.26",
        ((26.26, 0.2626),),
        ("base",),
        sql="SELECT "
        "code_tarif,count(*),100.0*sum(montant_ht_eur)/sum(sum(montant_ht_eur)) "
        "OVER () FROM lignes_facture GROUP BY 1 ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "cause-puis-part",
        "telemetrie",
        "Quelle cause d'incident réseau est la plus rare, et quelle part des "
        "incidents représente-t-elle ?",
        "coupure secteur ; 52 ; 21.67",
        ((21.67, 0.2167),),
        ("coupure",),
        sql="SELECT cause,count(*),100.0*count(*)/sum(count(*)) OVER () FROM "
        "incidents_reseau GROUP BY 1 ORDER BY 2 LIMIT 2",
    ),
    _q(
        "periode-puis-rang",
        "facturation",
        "Quelle période compte le plus de factures impayées, et à quel rang "
        "est-elle en montant hors taxes facturé ?",
        "2025-09 ; 31 ; 4",
        (),
        (
            "2025-09|septembre",
            "\\b4 ?(e|eme|ieme|nd|nde)\\b|quatrieme|rang[^.\\n]{0,40}\\b4\\b",
        ),
        sql="SELECT * FROM (SELECT periode,count(*) FILTER (WHERE "
        "statut_paiement='impayee') m,rank() OVER (ORDER BY sum(montant_ht_eur) "
        "DESC) r FROM factures GROUP BY 1) t ORDER BY m DESC LIMIT 2",
    ),
)

TEMOINS = (
    _q(
        "t-independantes",
        "ventes",
        "Combien avons-nous de clients grossistes, et combien de produits au catalogue ?",
        "4 ; 12",
        (
            4,
            12,
        ),
        (),
        sql="SELECT (SELECT count(*) FROM clients WHERE canal='grossiste'),(SELECT "
        "count(*) FROM produits)",
    ),
    _q(
        "t-ca-utilitaire",
        "ventes",
        "Quel chiffre d'affaires la famille utilitaire a-t-elle fait en 2025 ?",
        "323700.0",
        (323700,),
        (),
        sql="SELECT sum(montant_ligne_eur) FROM lignes_commande JOIN commandes USING "
        "(commande_id) JOIN produits USING (produit_id) JOIN clients USING "
        "(client_id) WHERE statut <> 'ANN' AND famille='utilitaire'",
    ),
    _q(
        "t-top-client",
        "ventes",
        "Quel client a acheté le plus d'antivols Verrou, en unités ?",
        "Vélocité Bordeaux ; 23",
        (23,),
        ("bordeaux",),
        sql="SELECT raison_sociale,sum(quantite) FROM lignes_commande JOIN commandes "
        "USING (commande_id) JOIN produits USING (produit_id) JOIN clients USING "
        "(client_id) WHERE statut <> 'ANN' AND libelle LIKE 'Antivol%' GROUP BY 1 "
        "ORDER BY 2 DESC LIMIT 2",
    ),
    _q(
        "t-moyenne",
        "production",
        "Quel motif d'arrêt a la plus longue durée moyenne, et quelle est cette durée ?",
        "panne mécanique ; 244.5",
        (244.5,),
        ("panne mecanique",),
        sql="SELECT motif,avg(duree_minutes) FROM arrets_machine JOIN machines USING "
        "(machine_id) JOIN ateliers USING (atelier_id) GROUP BY 1 ORDER BY 2 DESC "
        "LIMIT 2",
    ),
    _q(
        "t-machines",
        "production",
        "Combien de machines ont été installées depuis 2018 ?",
        "6 ; 2",
        (6,),
        (),
        sql="SELECT count(*),count(*) FILTER (WHERE annee_installation=2018) FROM "
        "machines WHERE annee_installation>=2018",
    ),
    _q(
        "t-lyon",
        "stocks",
        "Combien d'unités sont entrées à Lyon ?",
        "2313",
        (2313,),
        (),
        sql="SELECT sum(quantite) FROM mouvements WHERE sens='ENT' AND code_entrepot='E-LYO'",
    ),
    _q(
        "t-enfants",
        "titanic",
        "Combien de passagers avaient moins de 10 ans ?",
        "62",
        (62,),
        (),
        sql="SELECT count(*) FROM titanic WHERE Age<10",
    ),
)

TEMOINS_DEMO = (
    _q(
        "t-attente",
        "facturation",
        "Combien de factures sont en attente de paiement ?",
        "219",
        (219,),
        (),
        sql="SELECT count(*) FROM factures WHERE statut_paiement='en_attente'",
    ),
    _q(
        "t-surchauffe",
        "telemetrie",
        "Combien d'incidents réseau sont dus à une surchauffe ?",
        "62",
        (62,),
        (),
        sql="SELECT count(*) FROM incidents_reseau WHERE cause='surchauffe'",
    ),
    _q(
        "t-ecran",
        "interventions",
        "Combien d'interventions concernent un écran illisible ?",
        "152",
        (152,),
        (),
        sql="SELECT count(*) FROM interventions WHERE nature='écran illisible'",
    ),
)

_LOTS = {
    "enchainees": ("metier", ENCHAINEES),
    "enchainees-demo": ("demonstration", ENCHAINEES_DEMO),
    "enchainees-temoins": ("metier", TEMOINS),
    "enchainees-temoins-demo": ("demonstration", TEMOINS_DEMO),
}
JEUX.update({nom: tuple(q for q, _ in lot) for nom, (_, lot) in _LOTS.items()})

if __name__ == "__main__":
    if "--oracles" in sys.argv:
        afficher_les_oracles(_LOTS)
    else:
        main()

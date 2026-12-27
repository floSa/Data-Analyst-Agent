#!/usr/bin/env bash
# Dictionnaire de ventes, ancien (A) contre nouveau (B), application livrée ; relancée, elle reprend.
#   bash scripts/mesurer_dictionnaire_ventes.sh
# Même code, mêmes sources et même base : seul ventes.md change, pris dans le commit courant.
# 64 questions, deux passages, trois demandes à la fois, 45 minutes au plus.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p var
exec 9>var/dico.verrou
flock -n 9 || { echo "Une mesure tourne déjà."; exit 1; }
ICI=$PWD
PY=${PY:-$ICI/../data-analyst-durees/.venv/bin/python}
CLE=${CLE:-$HOME/mes_projets/Projet-IA/LLM-Service/service/scripts/cle.sh}
PUBLIEE=a49c7f8
DICO=sources/metier/dictionnaires/ventes.md
BASE=essai-objets-dico
NOM_CLE=essai-objets
SORTIE=$ICI/var/dico
export DAA_PG_HOST=localhost DAA_PG_PORT=55447 DAA_PG_USER=postgres DAA_PG_PASSWORD=postgres

nettoyer() {
    "$CLE" revoquer "$NOM_CLE" >/dev/null 2>&1 || echo "Clé $NOM_CLE : à révoquer à la main."
    rm -f "$ICI/var/dico-A/.env" "$ICI/var/dico-B/.env"
    docker rm -fv "$BASE" >/dev/null 2>&1 || true
}
trap nettoyer EXIT
trap 'exit 130' INT TERM

rm -rf var/dico-A var/dico-B
mkdir -p "$SORTIE" var/dico-A
git archive "$PUBLIEE" | tar -x -C var/dico-A
docker rm -fv "$BASE" >/dev/null 2>&1 || true
docker run -d --name "$BASE" --memory 400m --cpus 1 -e POSTGRES_PASSWORD=postgres \
    -p 127.0.0.1:55447:5432 postgres:18.7-alpine >/dev/null
until docker exec "$BASE" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do sleep 1; done
(cd var/dico-A && PYTHONPATH=$PWD/src "$PY" scripts/seed_catalogue_metier.py >/dev/null)
"$CLE" revoquer "$NOM_CLE" >/dev/null 2>&1 || true
(umask 077; : >var/dico-A/.env)
"$CLE" creer "$NOM_CLE" --dans "$ICI/var/dico-A/.env" --noms DAA_LLM_BASE_URL,DAA_LLM_API_KEY \
    --hote >/dev/null 2>&1
cp -a var/dico-A var/dico-B
git show "HEAD:$DICO" >"var/dico-B/$DICO"

poser() {
    local jeu=$1 passage=$2 version=$3
    cd "$ICI/var/dico-$version"
    PYTHONPATH=$PWD/src DAA_CATALOG_PATH=sources/metier/catalogue.yaml "$PY" \
        "$ICI/scripts/questions_dictionnaire_ventes.py" --jeu "$jeu" --tirages 1 \
        --json "$SORTIE/$jeu-$passage-$version.json" >>"$SORTIE/$jeu-$passage-$version.log" 2>&1
}
export -f poser
export PY SORTIE ICI
# A et B se suivent, pour vivre les mêmes moments du service.
for passage in 1 2; do
    for jeu in sommes temoins; do
        echo "$jeu $passage A"
        echo "$jeu $passage B"
    done
done >var/dico.liste
timeout 2700 xargs -P 3 -I{} bash -c 'poser {}' <var/dico.liste || echo "Mesure incomplète."
PYTHONPATH=$ICI/var/dico-A/src "$PY" scripts/decision_dictionnaire_ventes.py "$SORTIE" |
    tee "$SORTIE/decision.txt"

#!/usr/bin/env bash
# Mesure du contrôle des objets comptés, d'une seule commande ; relancée, elle reprend.
#   bash scripts/mesurer_objets.sh
# Version publiée (A) contre version corrigée (B), 83 questions, deux passages, trois demandes à la
# fois, une heure au plus. Crée une base et une clé d'essai, applique la règle, nettoie.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p var
exec 9>var/objets.verrou
flock -n 9 || { echo "Une mesure tourne déjà."; exit 1; }
PY=${PY:-$PWD/../data-analyst-durees/.venv/bin/python}
CLE=${CLE:-$HOME/mes_projets/Projet-IA/LLM-Service/service/scripts/cle.sh}
PUBLIEE=${PUBLIEE:-680a9f0}
BASE=essai-objets-mesure
NOM_CLE=essai-objets
SORTIE=${SORTIE:-var/objets}
export DAA_PG_HOST=localhost DAA_PG_PORT=55448 DAA_PG_USER=postgres DAA_PG_PASSWORD=postgres

nettoyer() {
    "$CLE" revoquer "$NOM_CLE" >/dev/null 2>&1 || echo "Clé $NOM_CLE : à révoquer à la main."
    rm -f .env
    docker stop "$BASE" >/dev/null 2>&1 && docker rm -v "$BASE" >/dev/null 2>&1 || true
}
trap nettoyer EXIT
trap 'exit 130' INT TERM

mkdir -p "$SORTIE" var/publiee
git archive "$PUBLIEE" src | tar -x -C var/publiee
docker rm -fv "$BASE" >/dev/null 2>&1 || true
docker run -d --name "$BASE" --memory 400m --cpus 1 -e POSTGRES_PASSWORD=postgres \
    -p 127.0.0.1:55448:5432 postgres:18.7-alpine >/dev/null
until docker exec "$BASE" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do sleep 1; done
export PYTHONPATH=$PWD/src
"$PY" scripts/seed_catalogue_metier.py >/dev/null
"$PY" scripts/seed_catalogue_demonstration.py >/dev/null
"$CLE" revoquer "$NOM_CLE" >/dev/null 2>&1 || true
(umask 077; : >.env)
"$CLE" creer "$NOM_CLE" --dans "$PWD/.env" --noms DAA_LLM_BASE_URL,DAA_LLM_API_KEY --hote \
    >/dev/null 2>&1

poser() {
    local jeu=$1 passage=$2 version=$3 catalogue=metier code=$PWD/src
    [[ $jeu != *demo ]] || catalogue=demonstration
    [ "$version" = B ] || code=$PWD/var/publiee/src
    PYTHONPATH=$code DAA_CATALOG_PATH=sources/$catalogue/catalogue.yaml "$PY" \
        scripts/questions_objets.py --jeu "$jeu" --tirages 1 \
        --json "$SORTIE/$jeu-$passage-$version.json" >>"$SORTIE/$jeu-$passage-$version.log" 2>&1
}
export -f poser
export PY SORTIE
# Les longues d'abord ; A et B se suivent, pour vivre les mêmes moments du service.
for passage in 1 2; do
    for jeu in objets objetsdemo; do echo "$jeu $passage A"; echo "$jeu $passage B"; done
done >var/objets.liste
for passage in 1 2; do
    for jeu in tobjets tobjetsdemo; do echo "$jeu $passage A"; echo "$jeu $passage B"; done
done >>var/objets.liste
timeout 3600 xargs -P 3 -I{} bash -c 'poser {}' <var/objets.liste ||
    { echo "Mesure incomplète : relancer la même commande."; exit 1; }
PYTHONPATH=$PWD/src "$PY" scripts/decision_objets.py "$SORTIE" | tee "$SORTIE/decision.txt"

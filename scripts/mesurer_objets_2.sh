#!/usr/bin/env bash
# Second et dernier jugement du contrôle des objets comptés ; relancée, elle reprend.
#   bash scripts/mesurer_objets_2.sh
# Version publiée (A) contre la même avec le contrôle (B), code et sources figés par leur commit.
# 94 questions, deux passages, trois demandes à la fois, une heure au plus.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p var
exec 9>var/objets2.verrou
flock -n 9 || { echo "Une mesure tourne déjà."; exit 1; }
ICI=$PWD
PY=${PY:-$ICI/../data-analyst-durees/.venv/bin/python}
CLE=${CLE:-$HOME/mes_projets/Projet-IA/LLM-Service/service/scripts/cle.sh}
PUBLIEE=63ac9f7
CONTROLE=5e0e13e
BASE=essai-objets-mesure
NOM_CLE=essai-objets
SORTIE=$ICI/var/objets2
export DAA_PG_HOST=localhost DAA_PG_PORT=55448 DAA_PG_USER=postgres DAA_PG_PASSWORD=postgres

nettoyer() {
    "$CLE" revoquer "$NOM_CLE" >/dev/null 2>&1 || echo "Clé $NOM_CLE : à révoquer à la main."
    rm -f "$ICI/var/reference/.env"
    docker stop "$BASE" >/dev/null 2>&1 && docker rm -v "$BASE" >/dev/null 2>&1 || true
}
trap nettoyer EXIT
trap 'exit 130' INT TERM

rm -rf var/reference var/controle
mkdir -p "$SORTIE" var/reference var/controle
git archive "$PUBLIEE" | tar -x -C var/reference
git archive "$CONTROLE" src | tar -x -C var/controle
docker rm -fv "$BASE" >/dev/null 2>&1 || true
docker run -d --name "$BASE" --memory 400m --cpus 1 -e POSTGRES_PASSWORD=postgres \
    -p 127.0.0.1:55448:5432 postgres:18.7-alpine >/dev/null
until docker exec "$BASE" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do sleep 1; done
cd var/reference
export PYTHONPATH=$PWD/src
for catalogue in metier demonstration realiste; do
    "$PY" "scripts/seed_catalogue_$catalogue.py" >/dev/null
done
"$CLE" revoquer "$NOM_CLE" >/dev/null 2>&1 || true
(umask 077; : >.env)
"$CLE" creer "$NOM_CLE" --dans "$PWD/.env" --noms DAA_LLM_BASE_URL,DAA_LLM_API_KEY --hote \
    >/dev/null 2>&1

poser() {
    local jeu=$1 passage=$2 version=$3 catalogue code=$PWD/src
    case $jeu in
        *.metier) catalogue=sources/metier ;;
        *.demo) catalogue=sources/demonstration ;;
        *) catalogue=tests/catalogues/realiste ;;
    esac
    [ "$version" = A ] || code=$ICI/var/controle/src
    PYTHONPATH=$code DAA_CATALOG_PATH=$catalogue/catalogue.yaml "$PY" \
        "$ICI/scripts/questions_objets_2.py" --jeu "$jeu" --tirages 1 \
        --json "$SORTIE/$jeu-$passage-$version.json" >>"$SORTIE/$jeu-$passage-$version.log" 2>&1
}
export -f poser
export PY SORTIE ICI
# Les longues d'abord ; A et B se suivent, pour vivre les mêmes moments du service.
for passage in 1 2; do
    for jeu in objets.demo objets.metier temoins.metier temoins.demo objets.realiste temoins.realiste; do
        echo "$jeu $passage A"
        echo "$jeu $passage B"
    done
done >"$ICI/var/objets2.liste"
timeout 3600 xargs -P 3 -I{} bash -c 'poser {}' <"$ICI/var/objets2.liste" ||
    { echo "Mesure incomplète."; exit 1; }
PYTHONPATH=$ICI/var/controle/src "$PY" "$ICI/scripts/decision_objets_2.py" "$SORTIE" |
    tee "$SORTIE/decision.txt"

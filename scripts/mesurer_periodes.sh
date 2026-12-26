#!/usr/bin/env bash
# Mesure du contrôle des périodes, d'une seule commande ; relancée, elle reprend où elle s'était arrêtée.
#   bash scripts/mesurer_periodes.sh
# Crée une base et une clé d'essai, pose 44 questions deux fois, applique la règle, nettoie.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p var
exec 9>var/periodes.verrou
flock -n 9 || { echo "Une mesure tourne déjà."; exit 1; }
PY=${PY:-$PWD/../data-analyst-durees/.venv/bin/python}
CLE=${CLE:-$HOME/mes_projets/Projet-IA/LLM-Service/service/scripts/cle.sh}
BASE=essai-periodes-pg
SORTIE=${SORTIE:-var/periodes}
export PYTHONPATH=$PWD/src
export DAA_PG_HOST=localhost DAA_PG_PORT=55443 DAA_PG_USER=postgres DAA_PG_PASSWORD=postgres

nettoyer() {
    "$CLE" revoquer essai-periodes >/dev/null 2>&1 || echo "Clé essai-periodes : à révoquer à la main."
    rm -f .env
    docker stop "$BASE" >/dev/null 2>&1 && docker rm -v "$BASE" >/dev/null 2>&1 || true
}
trap nettoyer EXIT
trap 'exit 130' INT TERM

mkdir -p "$SORTIE"
docker rm -fv "$BASE" >/dev/null 2>&1 || true
docker run -d --name "$BASE" --memory 400m --cpus 1 -e POSTGRES_PASSWORD=postgres \
    -p 127.0.0.1:55443:5432 postgres:18.7-alpine >/dev/null
until docker exec "$BASE" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do sleep 1; done
"$PY" scripts/seed_catalogue_metier.py >/dev/null
"$PY" scripts/seed_catalogue_demonstration.py >/dev/null
"$CLE" revoquer essai-periodes >/dev/null 2>&1 || true
(umask 077; : >.env)
"$CLE" creer essai-periodes --dans "$PWD/.env" --noms DAA_LLM_BASE_URL,DAA_LLM_API_KEY --hote \
    >/dev/null 2>&1
chmod 600 .env

suites=()
for passage in 1 2; do
    for jeu in periodes periodes-demo; do
        catalogue=metier
        [ "$jeu" = periodes ] || catalogue=demonstration
        DAA_CATALOG_PATH=sources/$catalogue/catalogue.yaml "$PY" \
            scripts/questions_periodes.py --jeu "$jeu" --tirages 1 \
            --json "$SORTIE/$jeu-$passage.json" >>"$SORTIE/$jeu-$passage.log" 2>&1 &
        suites+=($!)
    done
done
echec=0
for suite in "${suites[@]}"; do wait "$suite" || echec=1; done
[ "$echec" = 0 ] || { echo "Mesure incomplète : relancer la même commande."; exit 1; }
"$PY" scripts/questions_periodes.py --decider "$SORTIE"/*.json | tee "$SORTIE/decision.txt"

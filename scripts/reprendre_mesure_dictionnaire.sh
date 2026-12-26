#!/usr/bin/env bash
# Reprend la mesure des dictionnaires là où elle s'est arrêtée (docs/donner-le-sens-d-une-base.md).
# Crée sa base et sa clé, et les supprime en partant, même après une interruption.
#
#   scripts/reprendre_mesure_dictionnaire.sh        # 85 minutes au plus
#   scripts/reprendre_mesure_dictionnaire.sh 0      # à vide : tout est préparé, rien n'est demandé
set -euo pipefail
cd "$(dirname "$0")/.."
NOM=essai-dictionnaire
CLE="${LLM_SERVICE:-$HOME/mes_projets/Projet-IA/LLM-Service/service}/scripts/cle.sh"
DOSSIER=docs/mesures/dictionnaire-assiste-2026-12-26
SECRET=$(mktemp)
ranger() {
  "$CLE" revoquer "$NOM" || true
  rm -f "$SECRET"
  docker rm -f "$NOM-pg" >/dev/null
}
trap ranger EXIT
export DAA_PG_USER=postgres DAA_PG_PASSWORD=postgres DAA_PG_HOST=127.0.0.1 DAA_PG_PORT=55452
export DAA_WORKSPACE_DIR=$PWD/var/espaces
docker run -d --name "$NOM-pg" -m 400m --cpus 1 -e POSTGRES_PASSWORD="$DAA_PG_PASSWORD" \
  -p "127.0.0.1:$DAA_PG_PORT:5432" postgres:18.7-alpine >/dev/null
until docker exec "$NOM-pg" pg_isready -q -h 127.0.0.1; do sleep 1; done
uv run --no-sync python scripts/seed_catalogue_metier.py >/dev/null
uv run --no-sync python scripts/seed_catalogue_demonstration.py >/dev/null
"$CLE" creer "$NOM" --dans "$SECRET" --noms DAA_LLM_BASE_URL,DAA_LLM_API_KEY --hote >/dev/null
set -a; . "$SECRET"; set +a
uv run --no-sync python scripts/mesure_dictionnaire_assiste.py mesurer \
  "$DOSSIER" "$DOSSIER/releve-partiel.jsonl" --minutes "${1:-85}"

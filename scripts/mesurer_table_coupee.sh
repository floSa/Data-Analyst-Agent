#!/usr/bin/env bash
# Table coupée, version d'avant (A) contre version de cette copie (B) : dix questions, deux passages.
#   bash scripts/mesurer_table_coupee.sh <commit A> [questions_table_coupee|questions_tables_entieres] [modèle]
# Base de démonstration semée au préalable (DAA_PG_*) ; mêmes sources pour A et B, seul `src/` change.
set -euo pipefail
cd "$(dirname "$0")/.."
JEU=${2:-questions_table_coupee}
export DAA_LLM_MODEL=${3:-chat}
SUITE=$([ "$DAA_LLM_MODEL" = chat ] || echo "-$DAA_LLM_MODEL")
ICI=$PWD SORTIE=$PWD/var/$JEU$SUITE NOM_CLE=essai-$JEU
PY=${PY:-$ICI/../data-analyst-durees/.venv/bin/python}
CLE=${CLE:-$HOME/mes_projets/Projet-IA/LLM-Service/service/scripts/cle.sh}
export DAA_CATALOG_PATH=sources/demonstration/catalogue.yaml
nettoyer() { "$CLE" revoquer "$NOM_CLE" >/dev/null 2>&1; rm -f var/coupe.env; }
trap nettoyer EXIT
trap 'exit 130' INT TERM
rm -rf var/coupe-A; mkdir -p "$SORTIE" var/coupe-A
git archive "$1" src | tar -x -C var/coupe-A
"$CLE" revoquer "$NOM_CLE" >/dev/null 2>&1 || true
(umask 077; : >var/coupe.env)
"$CLE" creer "$NOM_CLE" --dans "$ICI/var/coupe.env" --noms DAA_LLM_BASE_URL,DAA_LLM_API_KEY \
    --hote >/dev/null 2>&1
set -a; . var/coupe.env; set +a
for passage in 1 2; do
    for version in A B; do
        code=$ICI/src; [ "$version" = B ] || code=$ICI/var/coupe-A/src
        [ -s "$SORTIE/$version-$passage.json" ] || PYTHONPATH=$code "$PY" \
            "scripts/$JEU.py" mesurer --json "$SORTIE/$version-$passage.json"
    done
done
PYTHONPATH=$ICI/src "$PY" "scripts/$JEU.py" decider "$SORTIE" | tee "$SORTIE/decision.txt"

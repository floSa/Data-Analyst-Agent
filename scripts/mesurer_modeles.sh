#!/usr/bin/env bash
# Comparatif de modèles pour l'agent ; relancée, chaque étape reprend.
#   bash scripts/mesurer_modeles.sh gemma 2    un passage de Gemma jusqu'à l'heure FIN, puis remise en place
#   bash scripts/mesurer_modeles.sh reprendre <modele> <passage>   commence ou reprend un passage
#   bash scripts/mesurer_modeles.sh petit  [options de « poser »]
#   bash scripts/mesurer_modeles.sh en-ligne   PAYANT : les modèles d'OpenRouter, dans l'ordre du plan
#   bash scripts/mesurer_modeles.sh charger    décharge le petit, démarre le gros dans un conteneur à part
#   bash scripts/mesurer_modeles.sh gros   [options de « poser »]
#   bash scripts/mesurer_modeles.sh remettre   supprime le gros, recharge le petit, vérifie qu'il répond
#   bash scripts/mesurer_modeles.sh fin        révoque la clé, supprime la base d'essai
# COUCHES : couches dont les experts restent en mémoire vive (30 en tout).
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-$PWD/../data-analyst-durees/.venv/bin/python}
CLE=${CLE:-$HOME/mes_projets/Projet-IA/LLM-Service/service/scripts/cle.sh}
MODELES=${MODELES:-$HOME/modeles-ia}
IMAGE=ghcr.io/mostlygeek/llama-swap:v272-cuda-b12282
FICHIER=lmstudio-community/gemma-4-26B-A4B-it-GGUF/gemma-4-26B-A4B-it-Q4_K_M.gguf
NOM_CLE=essai-modele GROS=essai-modele-gros BASE=essai-modele-base
LLAMA_SWAP=http://127.0.0.1:8081 SORTIE=var/modeles
export PYTHONPATH=$PWD/src DAA_PG_HOST=localhost DAA_PG_PORT=55461 DAA_PG_USER=postgres DAA_PG_PASSWORD=postgres
mkdir -p "$SORTIE"

libre() { awk '/MemAvailable/ {print int($2/1048576)}' /proc/meminfo; }
cle() {
    if [ ! -s var/cle.env ]; then
        (umask 077; : >var/cle.env)
        "$CLE" creer "$NOM_CLE" --dans "$PWD/var/cle.env" --noms ADRESSE_SERVICE,CLE_SERVICE --hote >/dev/null 2>&1
    fi
    set -a; . var/cle.env; set +a
}
poser() {
    "$PY" scripts/mesure_modeles.py poser "$@" 2>&1 | tee -a "$SORTIE/$1.log"
}

echanges() { awk '/^pswp(in|out) / {n += $2} END {print n}' /proc/vmstat; }  # pages, depuis le démarrage
surveiller() {  # la machine passe avant la mesure : 30 s d'échange disque soutenu, ou mémoire vide
    local avant maintenant suite=0
    avant=$(echanges)
    while sleep 5; do
        maintenant=$(echanges)
        # 12 800 pages de 4 Ko en 5 s : 10 Mo par seconde. L'activité compte, pas le remplissage.
        if [ $((maintenant - avant)) -gt 12800 ]; then suite=$((suite + 1)); else suite=0; fi
        echo "$(date +%T) $((maintenant - avant)) $(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" >>"$SORTIE/memoire.log"
        avant=$maintenant
        if [ "$suite" -ge 6 ] || [ "$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" -lt 1000 ]; then
            echo "Mémoire insuffisante : gros modèle arrêté."
            docker rm -f "$GROS" >/dev/null 2>&1; return
        fi
    done
}

case "${1:-}" in
gemma)
    trap 'kill $(jobs -p) 2>/dev/null; bash "$0" remettre' EXIT
    surveiller &
    # Moins de couches sur la carte à chaque essai, si la place manque.
    COUCHES=12 bash "$0" charger || COUCHES=16 bash "$0" charger || COUCHES=20 bash "$0" charger
    bash "$0" gros --passage "$2" --jusqu-a "${FIN:-00:16}" ;;
reprendre)
    nom=$2 passage=$3
    case "$nom" in
    petit) bash "$0" petit --passage "$passage" --en-parallele 4 --jusqu-a "${FIN:-00:16}" ;;
    gemma-26b-local) bash "$0" gemma "$passage" ;;
    *)
        set -a; . "$HOME/.openrouter.env"; set +a
        [ "$nom" = nemotron-3.5-lightning ] && gratuit=--gratuit-seulement
        poser "$nom" --adresse https://openrouter.ai/api/v1 --cle-env OPENROUTER_API_KEY \
            --passage "$passage" --en-parallele 3 --jusqu-a "${FIN:-00:16}" ${gratuit:-} ;;
    esac ;;
petit)
    shift; cle
    poser petit --adresse "$ADRESSE_SERVICE" --cle-env CLE_SERVICE "$@" ;;
en-ligne)
    # L'ordre du plan ; un modèle arrêté n'empêche pas les suivants, le budget arrête tout.
    for tour in qwen3.8-27b:1 deepseek-v4.1-flash:1 muse-glimmer-1.5:1 \
        qwen4-35b-a3b:2 inkling-2-mini:2 qwen3.8-27b:2 deepseek-v4.1-flash:2 muse-glimmer-1.5:2; do
        bash "$0" reprendre "${tour%:*}" "${tour#*:}" || true
    done
    "$PY" scripts/mesure_modeles.py etat ;;
charger)
    [ "$(libre)" -ge 11 ] || { echo "Seulement $(libre) Go de mémoire vive libre : refusé."; exit 3; }
    docker rm -f "$GROS" >/dev/null 2>&1 || true
    curl -fsS -X POST "$LLAMA_SWAP/api/models/unload/chat" >/dev/null
    until ! curl -fsS "$LLAMA_SWAP/running" | grep -q '"model":"chat"'; do sleep 1; done
    docker run -d --name "$GROS" --gpus all --cpus 8 --memory 12g --memory-swap 12g --oom-score-adj 1000 \
        -p 127.0.0.1:18096:8080 -v "$MODELES:/models:ro" --entrypoint /app/llama-server "$IMAGE" \
        --host 0.0.0.0 --port 8080 -ngl 99 -m "/models/$FICHIER" --alias gemma-4-26b \
        --n-cpu-moe "${COUCHES:-14}" --load-mode dio --threads 4 -np 1 -c 16384 -ub 512 \
        -ctk q8_0 -ctv q8_0 -fa on --jinja --cache-ram 1024 >/dev/null
    until curl -fs -m 2 http://127.0.0.1:18096/health >/dev/null 2>&1; do
        docker ps -q --filter "name=^$GROS$" | grep -q . || { docker logs --tail 15 "$GROS"; exit 1; }
        sleep 1
    done
    nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader
    echo "$(libre) Go de mémoire vive libre"; free -m | awk '/Swap/ {print "échange disque : " $3 " Mo"}' ;;
gros)
    shift
    poser gemma-26b-local --adresse http://127.0.0.1:18096/v1 "$@" ;;
remettre)
    docker rm -f "$GROS" >/dev/null 2>&1 || true
    cle
    curl -fsS -m 300 "$ADRESSE_SERVICE/chat/completions" -H "Authorization: Bearer $CLE_SERVICE" \
        -H 'Content-Type: application/json' -d '{"model":"chat","max_tokens":10,"messages":[{"role":"user","content":"Dis bonjour."}],"chat_template_kwargs":{"enable_thinking":false}}' |
        "$PY" -c 'import json,sys; print("le petit répond :", json.load(sys.stdin)["choices"][0]["message"]["content"])'
    curl -fsS "$LLAMA_SWAP/running" | grep -o '"model":"[^"]*","state":"[^"]*"' ;;
fin)
    "$CLE" revoquer "$NOM_CLE"; rm -f var/cle.env
    docker rm -fv "$BASE" >/dev/null ;;
*) sed -n '2,12p' "$0"; exit 2 ;;
esac

#!/usr/bin/env bash
# Comparatif de modèles pour l'agent ; relancée, chaque étape reprend.
#   bash scripts/mesurer_modeles.sh gemma 2    un passage de Gemma jusqu'à l'heure FIN, puis remise en place
#   bash scripts/mesurer_modeles.sh reprendre <modele> <passage>   commence ou reprend un passage
#   bash scripts/mesurer_modeles.sh petit  [options de « poser »]
#   bash scripts/mesurer_modeles.sh en-ligne   PAYANT : les modèles d'OpenRouter, dans l'ordre du plan
#   bash scripts/mesurer_modeles.sh charger    décharge le petit, démarre le gros dans un conteneur à part
#   bash scripts/mesurer_modeles.sh gros   [options de « poser »]
#   bash scripts/mesurer_modeles.sh remettre   supprime le gros, recharge le petit, vérifie qu'il répond
#   bash scripts/mesurer_modeles.sh repartir "0 2 4"  le léger : vitesse selon les couches en mémoire vive
#   bash scripts/mesurer_modeles.sh leger 1 2         le léger : ces passages, avec la répartition retenue
#   FIN=11:15 bash scripts/mesurer_modeles.sh leger-complet   les deux, en cédant la carte à `chat`
#   bash scripts/mesurer_modeles.sh fin        révoque la clé, supprime la base d'essai
# POIDS=leger : le fichier UD-IQ4_XS au lieu du Q4_K_M, pour « charger ».
# DETAIL=1 : journal complet du moteur (couches et tampons sur la carte).
# COUCHES : couches dont les experts restent en mémoire vive (30 en tout).
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-$PWD/../data-analyst-durees/.venv/bin/python}
CLE=${CLE:-$HOME/mes_projets/Projet-IA/LLM-Service/service/scripts/cle.sh}
MODELES=${MODELES:-$HOME/modeles-ia}
IMAGE=ghcr.io/mostlygeek/llama-swap:v272-cuda-b12282
FICHIER=lmstudio-community/gemma-4-26B-A4B-it-GGUF/gemma-4-26B-A4B-it-Q4_K_M.gguf
ALIAS=gemma-4-26b MEMOIRE_LIBRE=11
if [ "${POIDS:-}" = leger ]; then
    FICHIER=unsloth/gemma-4-26B-A4B-it-GGUF/gemma-4-26B-A4B-it-UD-IQ4_XS.gguf
    ALIAS=gemma-4-26b-lite MEMOIRE_LIBRE=6
fi
NOM_CLE=essai-modele GROS=essai-modele-gros BASE=essai-modele-base
LLAMA_SWAP=http://127.0.0.1:8081 SORTIE=var/modeles
LEGER=$SORTIE/leger  # répartition retenue, sondes, journaux du moteur, mémoire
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

veiller() {  # le léger : mémoire de la carte toutes les 2 s ; si `chat` revient, on lui rend la carte
    while sleep 2; do
        echo "$(date +%T) $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)" \
            "$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" >>"$LEGER/carte.log"
        if curl -fs -m 2 "$LLAMA_SWAP/running" | grep -q '"model":"chat"'; then
            echo "$(date +%T) chat rechargé par une autre application : léger arrêté, à reprendre." |
                tee -a "$LEGER/arrets.log"
            docker rm -f "$GROS" >/dev/null 2>&1
            # Sans cela, le banc attendrait cinq pannes avant de s'arrêter.
            pgrep -f "scripts/mesure_modeles.py poser gemma-26b-leger" | xargs -r kill
            return
        fi
    done
}
attendre_le_calme() {  # une minute sans aucun jeton écrit par `chat`, ou `chat` déjà déchargé
    local calme=0 avant=x vu
    while [ "$calme" -lt 12 ]; do
        vu=$(curl -fs -m 5 "$LLAMA_SWAP/running" | grep -q '"model":"chat"' &&
            curl -fs -m 5 "$LLAMA_SWAP/upstream/chat/metrics" |
            awk '/^llamacpp:(tokens_predicted_total|requests_processing)/ {printf "%s ", $2}') || true
        if [ "$vu" = "$avant" ] && [[ "$vu" != *" "[1-9]* ]]; then calme=$((calme + 1)); else calme=0; fi
        avant=$vu; sleep 5
    done
}

case "${1:-}" in
repartir)
    mkdir -p "$LEGER"
    trap 'bash "$0" remettre' EXIT
    cle
    for n in $2; do
        POIDS=leger COUCHES=$n bash "$0" charger || { echo "$n : ne se charge pas"; continue; }
        docker logs "$GROS" >"$LEGER/moteur-$n.log" 2>&1
        "$PY" scripts/sonde_vitesse.py "$n" | tee -a "$LEGER/repartition.jsonl"
    done ;;
leger)
    shift
    [ -s "$LEGER/couches" ] || { echo "Répartition à choisir d'abord : $LEGER/couches"; exit 2; }
    trap 'kill $(jobs -p) 2>/dev/null; bash "$0" remettre' EXIT
    POIDS=leger COUCHES=$(cat "$LEGER/couches") bash "$0" charger
    docker logs "$GROS" >"$LEGER/moteur-mesure.log" 2>&1
    surveiller &
    veiller &
    for passage in "$@"; do
        poser gemma-26b-leger --adresse http://127.0.0.1:18096/v1 --passage "$passage" \
            --jusqu-a "${FIN:-00:16}"
    done ;;
leger-complet)  # reprend tant qu'une autre application réclame `chat`, jusqu'à l'heure FIN
    fin=$(date -d "${FIN:?heure de fin, HH:MM}" +%s)
    while [ "$(date +%s)" -lt "$fin" ]; do
        attendre_le_calme
        bash "$0" leger 1 2 || true
        [ "$(wc -l <"$SORTIE/gemma-26b-leger.jsonl")" -ge 120 ] && break
    done ;;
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
    gemma-26b-leger) bash "$0" leger "$passage" ;;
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
    [ "$(libre)" -ge "$MEMOIRE_LIBRE" ] || { echo "Seulement $(libre) Go de mémoire vive libre : refusé."; exit 3; }
    docker rm -f "$GROS" >/dev/null 2>&1 || true
    curl -fsS -X POST "$LLAMA_SWAP/api/models/unload/chat" >/dev/null
    until ! curl -fsS "$LLAMA_SWAP/running" | grep -q '"model":"chat"'; do sleep 1; done
    docker run -d --name "$GROS" --gpus all --cpus 8 --memory 12g --memory-swap 12g --oom-score-adj 1000 \
        -p 127.0.0.1:18096:8080 -v "$MODELES:/models:ro" --entrypoint /app/llama-server "$IMAGE" \
        --host 0.0.0.0 --port 8080 -ngl 99 -m "/models/$FICHIER" --alias "$ALIAS" \
        --n-cpu-moe "${COUCHES:-14}" --load-mode dio --threads 4 -np 1 -c 16384 -ub 512 \
        -ctk q8_0 -ctv q8_0 -fa on --jinja --cache-ram 1024 ${DETAIL:+-lv 4} >/dev/null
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
*) sed -n '2,17p' "$0"; exit 2 ;;
esac

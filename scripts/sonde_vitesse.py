"""Vitesse du modèle posé sur le port d'essai, sur une requête fixe, hors des 60 questions.

    python scripts/sonde_vitesse.py <couches>     une ligne JSON ; appelée par mesurer_modeles.sh

Sert à choisir combien de couches restent en mémoire vive : la réponse n'est pas jugée. Mesure
aussi `embed` et `rerank` pendant que le modèle est chargé (ADRESSE_SERVICE, CLE_SERVICE).
"""

import json
import os
import statistics
import subprocess
import sys
import time

import httpx

TEXTE = "\n".join(
    f"Table atelier_{i} : identifiant entier, date de pose, poids en kilos {i * 37 % 101}, "
    f"couleur, site numéro {i * 13 % 29}, remarque libre du chef d'équipe."
    for i in range(70)
)
service = httpx.Client(
    base_url=os.environ["ADRESSE_SERVICE"],
    headers={"Authorization": f"Bearer {os.environ['CLE_SERVICE']}"},
    timeout=120,
)


def chrono(chemin: str, corps: dict) -> float:
    durees = []
    for _ in range(4):
        depart = time.monotonic()
        service.post(chemin, json=corps).raise_for_status()
        durees.append(time.monotonic() - depart)
    return round(1000 * statistics.median(durees[1:]))


essais = []
for tour in range(4):  # le premier chauffe, il n'est pas compté
    r = httpx.post(
        "http://127.0.0.1:18096/v1/chat/completions",
        timeout=600,
        json={
            "messages": [{"role": "user", "content": f"{tour}\n{TEXTE}\nDécris ces tables."}],
            "temperature": 0,
            "max_tokens": 200,
            "ignore_eos": True,
            "cache_prompt": False,
            "chat_template_kwargs": {"enable_thinking": False},
        },
    )
    essais.append(r.raise_for_status().json()["timings"])
memoire = subprocess.run(
    ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
    capture_output=True, text=True, check=True,
).stdout.strip()  # fmt: skip
bons = essais[1:]
print(
    json.dumps(
        {
            "couches_en_memoire_vive": int(sys.argv[1]),
            "secondes": round(
                statistics.median((t["prompt_ms"] + t["predicted_ms"]) / 1000 for t in bons), 2
            ),
            "jetons_lus": bons[0]["prompt_n"],
            "lus_par_s": round(statistics.median(t["prompt_per_second"] for t in bons)),
            "ecrits_par_s": round(statistics.median(t["predicted_per_second"] for t in bons), 1),
            "carte_mo": int(memoire),
            "embed_ms": chrono("embeddings", {"model": "embed", "input": TEXTE[:3000]}),
            "rerank_ms": chrono(
                "rerank",
                {"model": "rerank", "query": "poids", "documents": TEXTE.split("\n")[:20]},
            ),
        }
    )
)

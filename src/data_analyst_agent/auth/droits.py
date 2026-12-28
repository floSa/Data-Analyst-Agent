"""Quels groupes voient quelle source, quand la connexion commune est active.

Un fichier à part, relu à chaque requête : un droit retiré s'applique à la
requête suivante. Une source absente du fichier n'est vue par personne::

    [sources]
    ventes = ["/rh"]
"""

from __future__ import annotations

import tomllib
from collections.abc import Collection
from pathlib import Path


class DroitsIllisiblesError(RuntimeError):
    """Le fichier des droits manque ou se lit mal : personne ne voit rien."""


def sources_permises(fichier: Path, groupes: Collection[str]) -> frozenset[str]:
    try:
        sources = tomllib.loads(fichier.read_text(encoding="utf-8")).get("sources")
        if not isinstance(sources, dict):
            raise ValueError("la table [sources] manque")
        for nom, permis in sources.items():
            if not isinstance(permis, list) or not all(isinstance(g, str) and g for g in permis):
                raise ValueError(f"« {nom} » : une liste de groupes est attendue")
    except (OSError, ValueError) as exc:  # une erreur de syntaxe TOML est une ValueError
        raise DroitsIllisiblesError(f"{fichier} : {exc}") from exc
    return frozenset(nom for nom, permis in sources.items() if set(permis) & set(groupes))

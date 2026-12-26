"""Ce que les dictionnaires d'un catalogue ne décrivent pas, et ceux que le plafond coupe.

Aucun appel au modèle. Une table est décrite si le dictionnaire la nomme entre accents graves ; une
colonne, si sa section (le titre de niveau 2 qui nomme sa table) la nomme de même, ou si le texte
écrit ``table.colonne``. Un code (`ANN`) l'est s'il figure quelque part dans le texte. Être nommé
n'est pas être bien expliqué : cela, seule une relecture le dit.

Rend 1 s'il manque une table ou une colonne, ou si un dictionnaire est coupé : la commande sert de
contrôle après un changement de schéma. Les codes absents sont signalés sans faire échouer.

    uv run python scripts/couverture_dictionnaires.py sources/metier/catalogue.yaml
"""

from __future__ import annotations

import argparse
import re
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from profil_source import codes_visibles

from data_analyst_agent.agents.dictionnaire import preparer
from data_analyst_agent.agents.retrieval.catalog import load_catalog, open_source
from data_analyst_agent.agents.retrieval.sql import SchemaInfo
from data_analyst_agent.config import get_settings


@dataclass
class Couverture:
    tables: list[str] = field(default_factory=list)
    colonnes: list[str] = field(default_factory=list)
    codes: list[str] = field(default_factory=list)
    coupees: tuple[str, ...] = ()
    total: int = 0

    @property
    def complete(self) -> bool:
        return not (self.tables or self.colonnes or self.coupees)


def _nomme(texte: str, nom: str) -> bool:
    return re.search(rf"`[^`\n]*(?<!\w){re.escape(nom)}(?!\w)[^`\n]*`", texte) is not None


def couvrir(schema: SchemaInfo, texte: str, plafond: int) -> Couverture:
    bilan = Couverture(coupees=preparer(texte, plafond).sections_ecartees)
    sections = re.split(r"^## ", texte, flags=re.MULTILINE)[1:]
    for table in schema.tables:
        bilan.total += len(table.columns)
        if not _nomme(texte, table.name):
            bilan.tables.append(table.name)
        siennes = [s for s in sections if _nomme(s.partition("\n")[0], table.name)]
        ou = texte if len(schema.tables) == 1 else "\n".join(siennes)
        for c in table.columns:
            entiere = f"{table.name}.{c.name}"
            if not _nomme(ou, c.name) and not _nomme(texte, entiere):
                bilan.colonnes.append(entiere)
            absents = [v for v in codes_visibles(c) if v not in texte]
            bilan.codes += [f"{entiere} = {v}" for v in absents]
    return bilan


def main() -> int:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("catalogues", type=Path, nargs="+")
    parseur.add_argument("--source", help="une seule source")
    args = parseur.parse_args()
    plafond = get_settings().dictionary_max_chars
    complet = True
    for chemin in args.catalogues:
        for source in load_catalog(chemin).sources:
            if args.source and source.name != args.source:
                continue
            texte = source.dictionary_text()
            if texte is None:
                print(f"{source.name} : aucun dictionnaire")
                complet = False
                continue
            with closing(open_source(source)) as adapter:
                bilan = couvrir(adapter.schema(), texte, plafond)
            complet = complet and bilan.complete
            decrites = bilan.total - len(bilan.colonnes)
            print(
                f"{source.name} : {decrites} colonnes décrites sur {bilan.total}, "
                f"{len(texte)} caractères sur {plafond}"
            )
            for titre, manques in (
                ("tables absentes", bilan.tables),
                ("colonnes absentes", bilan.colonnes),
                ("sections coupées par le plafond", bilan.coupees),
                ("codes sans explication", bilan.codes),
            ):
                if manques:
                    print(f"  {titre} : {', '.join(manques)}")
    return 0 if complet else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Chemical structures: [[smiles:...]] placeholders -> SVG via RDKit."""
from __future__ import annotations

import re
from functools import lru_cache

from rdkit import Chem, RDLogger
from rdkit.Chem.Draw import rdMolDraw2D

RDLogger.DisableLog("rdApp.*")

PLACEHOLDER = re.compile(r"\[\[smiles:([^\]]+)\]\]")


def valid_smiles(smiles: str) -> bool:
    return Chem.MolFromSmiles(smiles.strip()) is not None


@lru_cache(maxsize=2048)
def smiles_svg(smiles: str, width: int = 140, height: int = 90) -> str | None:
    mol = Chem.MolFromSmiles(smiles.strip())
    if mol is None:
        return None
    d = rdMolDraw2D.MolDraw2DSVG(width, height)
    opts = d.drawOptions()
    opts.clearBackground = False
    opts.bondLineWidth = 1.4
    opts.fixedFontSize = 13
    opts.padding = 0.08
    opts.useBWAtomPalette()  # print is black and white: no red O / blue N heteroatoms
    d.DrawMolecule(mol)
    d.FinishDrawing()
    out = d.GetDrawingText()
    return out[out.index("<svg"):]  # drop XML prolog so it can be inlined in HTML


def invalid_placeholders(*texts: str) -> list[str]:
    bad = []
    for t in texts:
        for m in PLACEHOLDER.finditer(t or ""):
            if not valid_smiles(m.group(1)):
                bad.append(m.group(1))
    return bad

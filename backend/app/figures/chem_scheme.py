"""Stem figures of kind "chem": deterministic RDKit drawings (PNG) of a structure, a labelled set of structures
(I, II, III ...) or a reaction scheme with its conditions over the arrow.

Ported from the bitqgen figure engine. Inline [[smiles:...]] placeholders are still drawn by chem_rdkit.py."""
from __future__ import annotations

from pathlib import Path

from rdkit import Chem, RDLogger
from rdkit.Chem import AllChem, Draw
from rdkit.Chem.Draw import rdMolDraw2D

RDLogger.DisableLog("rdApp.*")


# Drawn at a fixed bond length so every structure (and all four options) share one scale,
# rendered at 3x for crisp print, then cropped to the ink.
SCALE = 3
BOND_PX = 32 * SCALE          # bond length in the PNG
BOND_PCT = 5.5                # printed bond length as % of the column (~4.8 mm on A4 two-column)


def _opts(d):
    o = d.drawOptions()
    o.fixedBondLength = BOND_PX
    o.bondLineWidth = 2 * SCALE
    o.scaleBondWidth = False
    # labels ~body-text size in print (font px relative to bond length)
    o.fixedFontSize = 26 * SCALE
    o.minFontSize = 22 * SCALE
    o.maxFontSize = 30 * SCALE
    o.addStereoAnnotation = False
    o.padding = 0.02
    o.clearBackground = True
    o.useBWAtomPalette()


def _crop(png: bytes, out: Path) -> None:
    """Trim the white margin (keep a small border) so the printed width matches the molecule."""
    import io
    from PIL import Image, ImageChops
    im = Image.open(io.BytesIO(png)).convert("RGB")
    bbox = ImageChops.difference(im, Image.new("RGB", im.size, "white")).getbbox()
    if bbox:
        pad = 6 * SCALE
        im = im.crop((max(0, bbox[0] - pad), max(0, bbox[1] - pad),
                      min(im.width, bbox[2] + pad), min(im.height, bbox[3] + pad)))
    im.save(out, dpi=(300, 300))


def valid_smiles(smi: str) -> bool:
    smi = (smi or "").strip()
    if not smi:
        return False
    if ">" in smi:
        try:
            return AllChem.ReactionFromSmarts(smi, useSmiles=True) is not None
        except Exception:
            return False
    return Chem.MolFromSmiles(smi) is not None


def draw_smiles(smi: str, out: Path, size: tuple[int, int] | None = None) -> Path:
    """Render a molecule or a reaction ('A.B>>C' or 'A>reagent>C') to a cropped PNG."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    smi = smi.strip()
    if ">" in smi:
        rxn = AllChem.ReactionFromSmarts(smi, useSmiles=True)
        if rxn is None:
            raise ValueError(f"bad reaction SMILES: {smi}")
        heavy = sum(m.GetNumAtoms() for m in list(rxn.GetReactants()) + list(rxn.GetProducts()))
        n = rxn.GetNumReactantTemplates() + rxn.GetNumProductTemplates()
        w, h = size or (min(4200, (BOND_PX * 3 + 220) * n + 300 + heavy * 30), BOND_PX * 7)
        d = rdMolDraw2D.MolDraw2DCairo(w, h)
        _opts(d)
        d.DrawReaction(rxn)
    else:
        mol = Chem.MolFromSmiles(smi)
        if mol is None:
            raise ValueError(f"bad SMILES: {smi}")
        AllChem.Compute2DCoords(mol)
        # canvas big enough that the fixed bond length is never shrunk to fit
        xs = [mol.GetConformer().GetAtomPosition(i) for i in range(mol.GetNumAtoms())]
        span_x = (max(p.x for p in xs) - min(p.x for p in xs)) if xs else 1
        span_y = (max(p.y for p in xs) - min(p.y for p in xs)) if xs else 1
        # RDKit 2D coords use bond length 1.5
        w, h = size or (int((span_x / 1.5 + 5) * BOND_PX), int((span_y / 1.5 + 5) * BOND_PX))
        d = rdMolDraw2D.MolDraw2DCairo(w, h)
        _opts(d)
        rdMolDraw2D.PrepareAndDrawMolecule(d, mol)
    d.FinishDrawing()
    _crop(d.GetDrawingText(), out)
    return out


def natural_width(path: Path, cap: int = 95) -> int:
    """Printed width (% of column) that keeps the fixed bond length, from the cropped PNG."""
    from PIL import Image
    w = Image.open(path).width
    return max(8, min(cap, round(w / BOND_PX * BOND_PCT)))


# ---------------------------------------------------------------------------------------------------
# Question figures: labelled structure sets (I, II, III ...) and reaction schemes with conditions.
# The plain draw_smiles() output carried neither: "rank I, II, III" questions failed verification
# because the solver could not tell which structure was which, and reaction conditions the brief asked
# for ("NaNO2, conc. H2SO4 above the arrow") were never printed.

import re as _re
from dataclasses import dataclass as _dataclass, field as _field

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]
_FONT_PATHS = ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
               "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
_LABEL = r"(VIII|VII|VI|IV|V|III|II|I|[A-DPQRS])"
_ORD = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "sixth": 5, "1st": 0, "2nd": 1,
        "3rd": 2, "4th": 3, "left": 0, "middle": 1, "right": -1, "last": -1}


@_dataclass
class ChemFigure:
    path: Path
    labels: list[str] = _field(default_factory=list)      # legends drawn under each structure
    conditions: str = ""                                    # text drawn above the reaction arrow
    problems: list[str] = _field(default_factory=list)      # deterministic self-check findings


def _font(px: int):
    from PIL import ImageFont
    for p in _FONT_PATHS:
        if Path(p).exists():
            return ImageFont.truetype(p, px)
    return ImageFont.load_default(size=px)


def parse_labels(brief: str, n: int, stem: str = "") -> list[str]:
    """Legends for n structures, in drawing order, from the drawing brief ("Label the first structure I
    and draw ...", "label it II", "structure P: ..."); falls back to I, II, III ... when the brief or stem
    refers to roman-numbered structures. [] when nothing says the structures are labelled."""
    text = brief or ""
    found: list[tuple[int, str]] = []
    for m in _re.finditer(r"[Ll]abel(?:l?ed)?\s+(?:it|this|the\s+(\w+)\s+(?:structure|compound|molecule|one))?"
                          r"\s*(?:as\s+)?[\"'“‘(]?" + _LABEL + r"(?![A-Za-z])", text):
        found.append((m.start(), m.group(2)))
    for m in _re.finditer(r"(?:[Ss]tructure|[Cc]ompound)\s+[\"'“‘(]?" + _LABEL + r"[\"'”’)]?\s*[:=(]", text):
        found.append((m.start(), m.group(1)))
    found.sort()
    labels = list(dict.fromkeys(lab for _, lab in found))
    if len(labels) == n:
        return labels
    both = f"{brief} {stem}"
    if _re.search(r"\bI\b[^A-Za-z]{0,6}\bII\b", both) or _re.search(r"\b(?:I|II|III),\s*(?:II|III)\b", both):
        return ROMAN[:n]
    if _re.search(r"\bP\b,\s*Q\b", both):
        return list("PQRS")[:n]
    if _re.search(r"\b(?:compounds?|structures?)\s+A\b.{0,12}\bB\b", both):
        return list("ABCD")[:n]
    return []


def parse_conditions(brief: str) -> tuple[str, str]:
    """(text above the arrow, text below it) named by a reaction-scheme brief."""
    def grab(where: str) -> str:
        q = r"[\"“‘']"
        qe = r"[\"”’']"
        for pat in (q + r"(.+?)" + qe + r"\s+(?:written\s+|shown\s+|placed\s+|printed\s+)?" + where +
                    r"\s+(?:it|the\s+(?:reaction\s+)?arrow)",
                    where + r"\s+(?:it|the\s+(?:reaction\s+)?arrow)\s*[,:]?\s*(?:write|label|put|show|with)?\s*" +
                    q + r"(.+?)" + qe,
                    r"with\s+([^.;\"“”]+?)\s+(?:written\s+)?" + where + r"\s+(?:it|the\s+(?:reaction\s+)?arrow)"):
            m = _re.search(pat, brief or "", _re.I)
            if m:
                return m.group(1).strip(" ,")
        return ""
    return grab(r"(?:above|over|on\s+top\s+of)"), grab(r"(?:below|under(?:neath)?|beneath)")


def _mol_png(smi: str, tmp: Path):
    from PIL import Image
    draw_smiles(smi, tmp)
    return Image.open(tmp).convert("RGB")


def _hcat(parts: list, gap: int):
    """Place images side by side, vertically centred, on white."""
    from PIL import Image
    w = sum(p.width for p in parts) + gap * (len(parts) - 1)
    h = max(p.height for p in parts)
    im = Image.new("RGB", (w, h), "white")
    x = 0
    for p in parts:
        im.paste(p, (x, (h - p.height) // 2))
        x += p.width + gap
    return im


def _text_img(text: str, px: int):
    from PIL import Image, ImageDraw
    f = _font(px)
    l, t, r, b = ImageDraw.Draw(Image.new("RGB", (1, 1))).textbbox((0, 0), text, font=f)
    im = Image.new("RGB", (r - l + 8, b - t + 8), "white")
    ImageDraw.Draw(im).text((4 - l, 4 - t), text, fill="black", font=f)
    return im


def _has_ink(im, box) -> bool:
    from PIL import ImageChops, Image
    region = im.crop(box)
    return ImageChops.difference(region, Image.new("RGB", region.size, "white")).getbbox() is not None


def draw_labelled(smiles: list[str], labels: list[str], out: Path) -> ChemFigure:
    """Structures side by side, each with its legend centred underneath; the legends are verified to be
    on the image (ink in each label cell) before returning."""
    import tempfile
    from PIL import Image, ImageDraw
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    px = 30 * SCALE
    with tempfile.TemporaryDirectory() as td:
        mols = [_mol_png(s, Path(td) / f"m{k}.png") for k, s in enumerate(smiles)]
    gap = BOND_PX * 2
    top = _hcat(mols, gap)
    label_h = int(px * 1.8)
    im = Image.new("RGB", (top.width, top.height + label_h), "white")
    im.paste(top, (0, 0))
    d = ImageDraw.Draw(im)
    f = _font(px)
    x, cells = 0, []
    for m, lab in zip(mols, labels):
        cx = x + m.width // 2
        d.text((cx, top.height + label_h // 2), f"({lab})", fill="black", font=f, anchor="mm")
        cells.append((x, top.height, x + m.width, top.height + label_h))
        x += m.width + gap
    im.save(out, dpi=(300, 300))
    probs = [f"legend {lab} was not drawn" for lab, c in zip(labels, cells) if not _has_ink(im, c)]
    if len(labels) != len(smiles):
        probs.append(f"{len(smiles)} structures but {len(labels)} legends")
    return ChemFigure(out, labels=list(labels), problems=probs)


def _formula_text(smi: str) -> str:
    from rdkit.Chem import rdMolDescriptors
    m = Chem.MolFromSmiles(smi)
    if m is None:
        return smi
    sub = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
    f = rdMolDescriptors.CalcMolFormula(m)
    core = f.rstrip("+-0123456789")
    charge = f[len(core):].translate(str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻"))
    return core.translate(sub) + charge


def draw_reaction(smi: str, out: Path, above: str = "", below: str = "") -> ChemFigure:
    """'R1.R2>agents>P' or 'R>>P' as R1 + R2 --(above / below)--> P, built from separately drawn molecules
    so condition text can be printed over the arrow (RDKit's own reaction drawing has no text slot).
    Agents in the SMILES become the arrow text when the brief names none."""
    import tempfile
    from PIL import Image, ImageDraw
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    parts = smi.strip().split(">")
    if len(parts) != 3:
        raise ValueError(f"bad reaction SMILES: {smi}")
    reac, agents, prod = (p.strip() for p in parts)
    if not above and agents:
        above = ", ".join(_formula_text(a) for a in agents.split("."))
    px = 26 * SCALE
    with tempfile.TemporaryDirectory() as td:
        def side(s: str, tag: str):
            mols = [_mol_png(x, Path(td) / f"{tag}{k}.png") for k, x in enumerate(s.split(".")) if x]
            if not mols:
                raise ValueError(f"empty side in reaction SMILES: {smi}")
            out_parts = []
            for k, m in enumerate(mols):
                if k:
                    out_parts.append(_text_img("+", px))
                out_parts.append(m)
            return _hcat(out_parts, BOND_PX // 3)
        left, right = side(reac, "r"), side(prod, "p")
    ta = _text_img(above, int(px * 0.8)) if above else None
    tb = _text_img(below, int(px * 0.8)) if below else None
    arrow_w = max(BOND_PX * 3, (max(ta.width if ta else 0, tb.width if tb else 0)) + BOND_PX)
    th = max(ta.height if ta else 0, tb.height if tb else 0)
    ah = 2 * th + BOND_PX
    arrow = Image.new("RGB", (arrow_w, ah), "white")
    d = ImageDraw.Draw(arrow)
    y = ah // 2
    d.line((6, y, arrow_w - 10, y), fill="black", width=2 * SCALE)
    d.polygon([(arrow_w - 4, y), (arrow_w - 4 - 9 * SCALE, y - 4 * SCALE), (arrow_w - 4 - 9 * SCALE, y + 4 * SCALE)],
              fill="black")
    if ta:
        arrow.paste(ta, ((arrow_w - ta.width) // 2, y - ta.height - 2 * SCALE))
    if tb:
        arrow.paste(tb, ((arrow_w - tb.width) // 2, y + 3 * SCALE))
    im = _hcat([left, arrow, right], BOND_PX // 2)
    im.save(out, dpi=(300, 300))
    probs = []
    ax = left.width + BOND_PX // 2
    ay = (im.height - ah) // 2
    if ta and not _has_ink(im, (ax, ay, ax + arrow_w, ay + y - 2)):
        probs.append("condition text above the arrow was not drawn")
    return ChemFigure(out, conditions=above, problems=probs)


def draw_for_question(smi: str, out: Path, brief: str = "", stem: str = "") -> ChemFigure:
    """The chemistry figure a question needs: a reaction scheme with its conditions, a labelled set of
    structures, or a single structure (draw_smiles)."""
    smi = (smi or "").strip()
    if ">" in smi:
        above, below = parse_conditions(brief)
        return draw_reaction(smi, out, above, below)
    frags = [f for f in smi.split(".") if f]
    if len(frags) > 1:
        labels = parse_labels(brief, len(frags), stem)
        if labels:
            return draw_labelled(frags, labels, out)
    draw_smiles(smi, out)
    return ChemFigure(Path(out))

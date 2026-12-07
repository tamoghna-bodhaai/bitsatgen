"""Paper -> DOCX via pandoc (LaTeX becomes native Word equations / OMML), then a two-column section layout."""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

import cairosvg
import pypandoc
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from ..figures.chem_rdkit import PLACEHOLDER, smiles_svg
from ..figures.svg import labelled_row
from ..models import LETTERS, Paper
from .html import VARIANTS, _escape_stars, option_layout

_U = re.compile(r"<u>(.*?)</u>", re.S)
_TAGS = re.compile(r"</?(?!u\b)[a-z][^>]*>", re.I)


class _Media:
    def __init__(self, root: Path):
        self.root = root
        self.n = 0

    def png(self, svg: str, scale: float = 2.0) -> Path | None:
        self.n += 1
        p = self.root / f"fig{self.n}.png"
        try:
            cairosvg.svg2png(bytestring=svg.encode(), write_to=str(p), scale=scale, background_color="white")
        except Exception:  # a malformed figure must not sink the whole document
            return None
        return p


def _svg_w(svg: str) -> float:
    m = re.search(r'width="([\d.]+)', svg)
    return float(m.group(1)) if m else 150


def _text(md: str, media: _Media) -> str:
    """Prepare stem/option/solution markdown for pandoc."""
    if not md:
        return ""

    def chem(m):
        svg = smiles_svg(m.group(1))
        if not svg:
            return f"`{m.group(1)}`"
        p = media.png(svg)
        return f"![]({p}){{width=32mm}}" if p else f"`{m.group(1)}`"

    md = PLACEHOLDER.sub(chem, md)
    md = _escape_stars(md)
    md = _U.sub(lambda m: f"[{m.group(1)}]{{.underline}}", md)
    md = _TAGS.sub("", md)
    return md.strip()


def _img(svg: str, media: _Media, max_mm: float = 80) -> str:
    w_mm = min(max_mm, _svg_w(svg) * 0.30)
    p = media.png(svg)
    return f"![]({p}){{width={w_mm:.0f}mm}}" if p else "*[figure unavailable]*"


def build_markdown(paper: Paper, variant: str, media: _Media) -> str:
    out = [f"# {paper.title}", "", f"**{VARIANTS[variant]}**", "",
           "Physics 1–30 · Chemistry 31–60 · English 61–70 · Logical Reasoning 71–90 · Mathematics 91–130 · "
           "Bonus 131–142 · Time: 3 hrs · +3/−1", ""]
    if variant == "answer_key":
        out.append("| " + " | ".join(["Q", "Ans"] * 5) + " |")
        out.append("|" + "---|" * 10)
        qs = paper.questions
        rows = (len(qs) + 4) // 5
        for r in range(rows):
            cells = []
            for c in range(5):
                i = c * rows + r
                cells += [f"**{qs[i].number}**", LETTERS[qs[i].answer]] if i < len(qs) else ["", ""]
            out.append("| " + " | ".join(cells) + " |")
        return "\n".join(out)

    seen = set()
    from ..models import SECTION_TITLES

    prev = None
    for q in paper.questions:
        if q.number == 131:
            out += ["", "**Bonus Questions (131 – 142)**", ""]
        elif paper.show_section_headers and q.section != prev and not q.bonus:
            out += ["", f"**{SECTION_TITLES[q.section]}**", ""]
        prev = q.section
        if q.passage and (q.group or q.number) not in seen:
            seen.add(q.group or q.number)
            out += ["*Read the passage and answer the question(s) that follow.*", "", _text(q.passage, media), ""]
        out.append(f"**{q.number}.** {_text(q.stem, media)}")
        out.append("")
        if q.figure_svg:
            out += [_img(q.figure_svg, media), ""]
        if q.option_svgs:
            row = labelled_row(q.option_svgs, max(_svg_w(s) for s in q.option_svgs),
                               max(float(re.search(r'height="([\d.]+)', s).group(1)) for s in q.option_svgs),
                               [f"({L})" for L in LETTERS])
            out += [_img(row, media, max_mm=85), ""]
            if any(q.options):
                out += ["   ".join(f"({L}) {_text(o, media)}" for L, o in zip(LETTERS, q.options)), ""]
        else:
            cols = option_layout(q)
            opts = [f"({L}) {_text(o, media)}" for L, o in zip(LETTERS, q.options)]
            if cols == 4:
                out += ["  ".join(opts), ""]
            elif cols == 2:
                out += [f"{opts[0]}  {opts[1]}", "", f"{opts[2]}  {opts[3]}", ""]
            else:
                for o in opts:
                    out += [o, ""]
        if variant == "solutions":
            out += [f"**Correct Option:** {LETTERS[q.answer]}", "", "**Solution:**", "", _text(q.solution, media), ""]
        out.append("")
    return "\n".join(out)


def _two_columns(docx_path: Path, title_paras: int = 3) -> None:
    doc = Document(str(docx_path))
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(10)
    for name in ("Body Text", "First Paragraph", "Compact"):
        if name in [s.name for s in doc.styles]:
            st = doc.styles[name]
            st.font.name = "Times New Roman"
            st.font.size = Pt(10)
            st.paragraph_format.space_after = Pt(3)
            st.paragraph_format.space_before = Pt(0)
    for name in ("Title", "Heading 1"):
        if name in [s.name for s in doc.styles]:
            st = doc.styles[name]
            st.font.name = "Times New Roman"
            st.font.size = Pt(15)
            st.font.bold = True
            st.font.color.rgb = RGBColor(0x11, 0x11, 0x11)
    for p in doc.paragraphs[:title_paras]:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # Title block in a one-column section, body in a two-column section with a separator line.
    body = doc.element.body
    paras = doc.paragraphs
    if len(paras) > title_paras:
        brk = paras[title_paras - 1]._p
        ppr = brk.get_or_add_pPr()
        sect = OxmlElement("w:sectPr")
        typ = OxmlElement("w:type")
        typ.set(qn("w:val"), "continuous")
        sect.append(typ)
        _page(sect)
        cols = OxmlElement("w:cols")
        cols.set(qn("w:num"), "1")
        sect.append(cols)
        ppr.append(sect)
    final = body.find(qn("w:sectPr"))
    if final is None:
        final = OxmlElement("w:sectPr")
        body.append(final)
    for el in list(final):
        if el.tag in (qn("w:cols"), qn("w:type"), qn("w:pgSz"), qn("w:pgMar")):
            final.remove(el)
    typ = OxmlElement("w:type")
    typ.set(qn("w:val"), "continuous")
    final.insert(0, typ)
    _page(final)
    cols = OxmlElement("w:cols")
    cols.set(qn("w:num"), "2")
    cols.set(qn("w:sep"), "1")
    cols.set(qn("w:space"), "454")
    final.append(cols)
    doc.save(str(docx_path))


def _page(sect) -> None:
    sz = OxmlElement("w:pgSz")
    sz.set(qn("w:w"), str(int(Mm(210).twips)))
    sz.set(qn("w:h"), str(int(Mm(297).twips)))
    sect.append(sz)
    mar = OxmlElement("w:pgMar")
    for k, v in (("top", 14), ("bottom", 14), ("left", 12), ("right", 12), ("header", 8), ("footer", 8), ("gutter", 0)):
        mar.set(qn(f"w:{k}"), str(int(Mm(v).twips)))
    sect.append(mar)


def write_docx(paper: Paper, variant: str, dest: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        media = _Media(Path(tmp))
        md = build_markdown(paper, variant, media)
        pypandoc.convert_text(
            md, "docx", format="markdown+tex_math_dollars+pipe_tables+bracketed_spans-implicit_figures-fancy_lists",
            outputfile=str(dest), extra_args=["--resource-path", tmp],
        )
    if variant != "answer_key":
        _two_columns(dest)
    else:
        doc = Document(str(dest))
        for name in ("Title", "Heading 1"):
            if name in [st.name for st in doc.styles]:
                doc.styles[name].font.color.rgb = RGBColor(0x11, 0x11, 0x11)
                doc.styles[name].font.name = "Times New Roman"
        for p in doc.paragraphs[:3]:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        doc.save(str(dest))

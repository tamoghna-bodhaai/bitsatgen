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
from ..models import LETTERS, Band, Brand, Paper
from . import brand as branding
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
    _apply_brand(dest, paper, variant)


# ------------------------------------------------------------------ branding: header / footer / masthead / watermark
_GREY = RGBColor(0x44, 0x44, 0x44)


def _rgb(hex_: str) -> RGBColor:
    return RGBColor.from_string(hex_.lstrip("#").upper())


def _field(par, instr: str) -> None:
    """A Word field (PAGE, NUMPAGES) that Word fills in when the page is laid out."""
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), instr)
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), "15")
    rpr.append(sz)
    r.append(rpr)
    t = OxmlElement("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    par._p.append(fld)


def _rule(par, side: str, color: str) -> None:
    ppr = par._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    el = OxmlElement(f"w:{side}")
    for k, v in (("val", "single"), ("sz", "4"), ("space", "4"), ("color", color.lstrip("#").upper())):
        el.set(qn(f"w:{k}"), v)
    bdr.append(el)
    ppr.append(bdr)


def _run(par, text: str, *, bold=False, color: RGBColor = _GREY, size: float = 7.5):
    r = par.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    return r


def _slot(par, content: str, brand: Brand | None, band: Band, ctx: branding.Ctx, logo: bytes | None) -> None:
    import io

    accent = _rgb(brand.accent) if brand else _GREY
    if content in branding.LOGO_SLOTS | branding.NAME_SLOTS | branding.TAGLINE_SLOTS:
        name = brand.institute.strip() if brand and content in branding.NAME_SLOTS else ""
        tag = brand.tagline.strip() if brand and content in branding.TAGLINE_SLOTS else ""
        if content in branding.LOGO_SLOTS and logo:
            par.add_run().add_picture(io.BytesIO(logo), height=Mm(7))
            if name or tag:
                _run(par, "  ")
        if name:
            _run(par, name, bold=True, color=accent)
        if name and tag:
            _run(par, "  ·  ", color=RGBColor(0x88, 0x88, 0x88))
        if tag:
            _run(par, tag)
    elif content == "paper_title":
        _run(par, ctx.title)
    elif content == "variant":
        _run(par, ctx.variant_title)
    elif content == "custom":
        _run(par, band.custom_text)
    elif content == "date":
        _run(par, ctx.date)
    elif content == "page":
        _run(par, "Page ")
        _field(par, "PAGE")
        _run(par, " / ")
        _field(par, "NUMPAGES")


def _band(par, band: Band, brand: Brand | None, ctx: branding.Ctx, logo: bytes | None, width, where: str) -> None:
    """Left / centre / right in one paragraph, split by a centre tab and a right tab (the standard Word layout)."""
    from docx.enum.text import WD_TAB_ALIGNMENT

    par.text = ""
    stops = par.paragraph_format.tab_stops
    stops.add_tab_stop(int(width / 2), WD_TAB_ALIGNMENT.CENTER)
    stops.add_tab_stop(int(width), WD_TAB_ALIGNMENT.RIGHT)
    for i, content in enumerate(band.slots()):
        if i:
            _run(par, "\t")
        _slot(par, content, brand, band, ctx, logo)
    if band.rule:
        _rule(par, "bottom" if where == "header" else "top", brand.accent if brand else "#444444")


def _watermark(par, png: bytes, shape_id: int) -> None:
    """Page-sized picture anchored in the header, centred on the page, behind the text."""
    import io

    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    run = par.add_run()
    run.add_picture(io.BytesIO(png), width=Mm(210), height=Mm(297))
    inline = run._r.xpath(".//wp:inline")[0]
    ext = inline.find(qn("wp:extent"))
    anchor = parse_xml(
        f'<wp:anchor {nsdecls("wp", "a", "pic", "r")} distT="0" distB="0" distL="0" distR="0" simplePos="0" '
        'relativeHeight="0" behindDoc="1" locked="1" layoutInCell="1" allowOverlap="1">'
        '<wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="page"><wp:align>center</wp:align></wp:positionH>'
        '<wp:positionV relativeFrom="page"><wp:align>center</wp:align></wp:positionV>'
        f'<wp:extent cx="{ext.get("cx")}" cy="{ext.get("cy")}"/>'
        '<wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
        f'<wp:docPr id="{shape_id}" name="Watermark {shape_id}"/><wp:cNvGraphicFramePr/></wp:anchor>'
    )
    anchor.append(inline.find(qn("a:graphic")))
    inline.getparent().replace(inline, anchor)


def _masthead(doc, brand: Brand, logo: bytes | None, width) -> None:
    """Institute block before the title: logo left/right of the name (borderless table) or centred above it."""
    import io

    if brand.masthead == "none" or not (brand.institute or logo):
        return
    from docx.text.paragraph import Paragraph

    first = doc.paragraphs[0]._p
    accent = _rgb(brand.accent)

    def new_par() -> Paragraph:
        """An empty paragraph inserted before the title."""
        el = OxmlElement("w:p")
        first.addprevious(el)
        return Paragraph(el, doc.paragraphs[0]._parent)
    if brand.masthead == "text_only":
        logo = None

    def text_into(cell_par, align):
        cell_par.alignment = align
        if brand.institute:
            _run(cell_par, brand.institute, bold=True, color=accent, size=15)
        if brand.tagline:
            cell_par.add_run().add_break()
            _run(cell_par, brand.tagline, color=RGBColor(0x33, 0x33, 0x33), size=9.5)

    if brand.masthead in ("logo_left", "logo_right") and logo:
        table = doc.add_table(rows=1, cols=2)
        table.autofit = False
        logo_w, text_w = Mm(32), int(width) - Mm(32)
        left_is_logo = brand.masthead == "logo_left"
        cells = table.rows[0].cells
        lc, tc = (cells[0], cells[1]) if left_is_logo else (cells[1], cells[0])
        lc.width, tc.width = logo_w, text_w
        lp = lc.paragraphs[0]
        lp.alignment = WD_ALIGN_PARAGRAPH.LEFT if left_is_logo else WD_ALIGN_PARAGRAPH.RIGHT
        lp.add_run().add_picture(io.BytesIO(logo), height=Mm(15))
        text_into(tc.paragraphs[0], WD_ALIGN_PARAGRAPH.LEFT if left_is_logo else WD_ALIGN_PARAGRAPH.RIGHT)
        from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT

        for c in cells:
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        first.addprevious(table._tbl)
        _rule(new_par(), "top", brand.accent)  # rule under the table, above the title
        return
    if logo:
        lp = new_par()
        lp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        lp.add_run().add_picture(io.BytesIO(logo), height=Mm(15))
    tp = new_par()
    text_into(tp, WD_ALIGN_PARAGRAPH.CENTER)
    _rule(tp, "bottom", brand.accent)


def _apply_brand(dest: Path, paper: Paper, variant: str) -> None:
    brand = paper.brand
    ctx = branding.make_ctx(paper, VARIANTS[variant])
    doc = Document(str(dest))
    logo = branding.logo_png(brand)
    sec = doc.sections[0]
    try:
        width = sec.page_width - sec.left_margin - sec.right_margin
    except TypeError:  # pandoc's answer-key section carries no page size: A4 with 12 mm margins
        width = Mm(186)
    header = brand.header if brand else branding.PLAIN_HEADER
    footer = brand.footer if brand else branding.PLAIN_FOOTER
    wm = branding.watermark_png(brand)
    # Each section (one-column title block, two-column body) gets its own copy: LibreOffice drops anchored
    # pictures from a header that is only linked to the previous section's.
    for i, s in enumerate(doc.sections):
        s.header.is_linked_to_previous = False
        s.footer.is_linked_to_previous = False
        hp = s.header.paragraphs[0]
        if not header.empty:
            _band(hp, header, brand, ctx, logo, width, "header")
        if not footer.empty:
            _band(s.footer.paragraphs[0], footer, brand, ctx, logo, width, "footer")
        if wm:
            _watermark(hp, wm, 4242 + i)
    if brand:
        _masthead(doc, brand, logo, width)
    doc.save(str(dest))

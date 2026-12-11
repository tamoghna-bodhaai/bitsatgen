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


def _svg_h(svg: str) -> float:
    m = re.search(r'height="([\d.]+)', svg)
    return float(m.group(1)) if m else 100


# Page geometry (see _page): A4, 12 mm side margins, two columns 8 mm apart.
_TEXT_MM = 186.0
_GAP_MM = 8.0
_COL_MM = (_TEXT_MM - _GAP_MM) / 2
_PX_MM = 25.4 / 96  # SVG user units are CSS px, the same size the PDF prints them at
_BODY_PT = 10.5  # the PDF prints at 10.6 pt

_MATH = re.compile(r"(\$\$.*?\$\$|\$[^$]*\$)", re.S)


def _bars(tex: str) -> str:
    """|x| -> \\left|x\\right| (a real OMML delimiter). A bare '|' in OMML is imported by LibreOffice as
    StarMath's '|' operator (logical or) and prints as '∨ … ¿'. Pairs are matched at the same brace depth;
    an unpaired bar (conditional probability, set-builder) becomes \\mid."""
    tex = tex.replace("\\lvert", "|").replace("\\rvert", "|").replace("\\vert", "|")
    bars, depth, open_at = [], 0, {}
    i = 0
    while i < len(tex):
        c = tex[i]
        if c == "\\":
            j = i + 1
            while j < len(tex) and tex[j].isalpha():
                j += 1
            word = tex[i + 1 : j]
            if word == "begin":  # \begin{array}{|c|c|}: the bars in a column spec are not delimiters
                m = re.match(r"\s*\{(\w+\*?)\}(\s*\{[^{}]*\})?", tex[j:])
                i = j + (m.end() if m else 0)
                continue
            if word in ("left", "right", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr"):
                while j < len(tex) and tex[j] == " ":
                    j += 1
                if j < len(tex) and tex[j] == "\\":  # \left\| , \left\langle
                    j += 1
                    while j < len(tex) and tex[j].isalpha():
                        j += 1
                i = j + 1  # skip the delimiter that belongs to it
            else:
                i = max(j, i + 2)  # \\| (norm), \\{ etc.
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            open_at.pop(depth, None)
            depth -= 1
        elif c == "|":
            if depth in open_at:
                bars.append((open_at.pop(depth), i))
            else:
                open_at[depth] = i
        i += 1
    out = list(tex)
    for a, b in bars:
        out[a], out[b] = "\\left|", "\\right|"
    for k in open_at.values():
        out[k] = "\\mid "
    return "".join(out)


_REL = re.compile(r"=|<|>|\\xrightarrow(?:\[[^\]]*\])?\{|(?:\\approx|\\neq?|\\le(?:q)?|\\ge(?:q)?|\\equiv|\\propto"
                  r"|\\Rightarrow|\\implies|\\rightarrow|\\longrightarrow|\\to|\\rightleftharpoons)(?![a-zA-Z])")
_ZWSP = "\u200b"
_REL_TEXT = {"=": "=", "<": "<", ">": ">", "approx": "≈", "ne": "≠", "neq": "≠", "le": "≤", "leq": "≤",
             "ge": "≥", "geq": "≥", "equiv": "≡", "propto": "∝", "Rightarrow": "⇒", "implies": "⇒",
             "rightarrow": "→", "longrightarrow": "⟶", "to": "→", "rightleftharpoons": "⇌"}


def _break_long(tex: str, limit: int = 34) -> list[str]:
    """Split a long formula after its top-level relations / arrows, as KaTeX does when it wraps inline maths.
    An OMML equation is one unbreakable box in LibreOffice, so a long chain ran off the column edge."""
    if len(tex) <= limit or "\\begin" in tex:
        return [tex]
    cuts, depth, i = [], 0, 0
    while i < len(tex):
        c = tex[i]
        if c == "\\":
            m = re.match(r"\\(left|right)\b", tex[i:])
            if m:
                depth += 1 if m.group(1) == "left" else -1
                i += m.end()
                continue
            m = _REL.match(tex, i)
            if m and depth == 0:
                end = m.end()
                if m.group(0).endswith("{"):  # \\xrightarrow{label}: cut after the label's group
                    d, end = 1, m.end()
                    while end < len(tex) and d:
                        d += {"{": 1, "}": -1}.get(tex[end], 0)
                        end += 1
                cuts.append((m.start(), end))
                i = end
                continue
            i += 2 if i + 1 < len(tex) and not tex[i + 1].isalpha() else len(re.match(r"\\[a-zA-Z]*", tex[i:]).group(0))
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif depth == 0 and c in "=<>" and not tex.startswith("\\", max(i - 1, 0)):
            cuts.append((i, i + 1))
        i += 1
    pieces, last = [], 0
    for start, k in cuts:
        if k - last >= 6 and len(tex) - k >= 3:  # no stub pieces
            rel = tex[start:k]
            # An equation that ends on a bare relation has no right operand: LibreOffice prints '¿' there.
            # As OMML normal text ('=' in quotes for StarMath) it needs none; Word shows the same sign.
            sym = _REL_TEXT.get(rel.lstrip("\\").rstrip("{"))
            pieces.append(tex[last:start] + (f"\\text{{{sym}}}" if sym else rel))
            last = k
    pieces.append(tex[last:])
    pieces = [x for x in pieces if x.strip()]
    return pieces if all(_balanced(x) for x in pieces) else [tex]


def _balanced(tex: str) -> bool:
    d = 0
    for c in tex.replace("\\{", "").replace("\\}", ""):
        d += {"{": 1, "}": -1}.get(c, 0)
        if d < 0:
            return False
    return d == 0


def _drop_empty_display(md: str) -> str:
    """'an $$-hydrogen … has no $$-hydrogen' (a command lost upstream) pairs two empty '$$' into one display
    formula that swallows the prose between them. Display maths never holds '$' or running words."""
    def fix(m):
        body = m.group(1)
        if "$" in body or (re.search(r"[A-Za-z]{3,}[ ,;.]+[A-Za-z]{3,}[ ,;.]+[A-Za-z]{3,}", body) and "\\text" not in body):
            return body
        return m.group(0)
    return re.sub(r"\$\$(.*?)\$\$", fix, md, flags=re.S)


def _fix_math(md: str, limit: int = 34) -> str:
    parts = _MATH.split(_drop_empty_display(md))
    for i in range(1, len(parts), 2):
        if parts[i] in ("$$", "$$$$"):  # empty math (a lost command): drop it rather than swallow the text after
            parts[i] = ""
            continue
        display = parts[i].startswith("$$")
        tex = parts[i][2:-2] if display else parts[i][1:-1]
        tex = re.sub(r"\{\\(rm|bf|it)\s+([^{}]*)\}", lambda m: "{\\math%s{%s}}" % (m.group(1), m.group(2)), tex)
        m = re.fullmatch(r"\s*\\begin\{(aligned|align\*?|gathered|eqnarray\*?|split)\}(.*)\\end\{\1\}\s*", tex, re.S)
        if m:  # LibreOffice cannot import OMML alignment points ('&' prints as '∧¿'): one line per row
            rows = [r.replace("&", "").strip() for r in re.split(r"\\\\(?:\[[^\]]*\])?", m.group(2)) if r.strip()]
            parts[i] = "\n".join(_fix_math(f"${r}$", limit) for r in rows)
            continue
        if re.search(r"(?<!\\)\|\s*\|", tex):  # Ag|Ag+||Cu2+|Cu: cell notation, the bars are separators
            tex = re.sub(r"(?<!\\)(?<!\\left)(?<!\\right)\|", r"\\mid ", tex)
        elif "|" in tex or "vert" in tex:
            tex = _bars(tex)
        # [Ag^+]_L, [Fe(CN)_6]^{4-}: texmath gives the script to the lone ']' and LibreOffice then loses the
        # whole formula (an unmatched bracket). Grouping the bracket makes it the script's base.
        tex = re.sub(r"(?<!\\)(?<!\\left)(\[[^\[\]$]*(?<!\\right)\])(?=\s*[_^])", r"{\1}", tex)
        m = _REL.match(tex.lstrip())
        if m and not m.group(0).endswith("{"):  # '$=60+10=70$' continues a line: '=' has no left operand
            sym = _REL_TEXT.get(m.group(0).lstrip("\\"))
            if sym:
                tex = f"\\text{{{sym}}}" + tex.lstrip()[m.end():]
        lim = max(limit, 46) if display else limit
        wrap = re.fullmatch(r"\\mathrm\{(.*)\}", tex.strip(), re.S)
        if wrap and _balanced(wrap.group(1)):  # \\mathrm{CH_3COOH<HCOOH<…}: break inside the font group
            pieces = [f"\\mathrm{{{x}}}" for x in _break_long(wrap.group(1), lim)]
        else:
            pieces = _break_long(tex, lim)
        if len(pieces) > 1:  # separate equations with a zero-width break between them
            parts[i] = _ZWSP.join(f"${x.strip()}$" for x in pieces)
        else:
            parts[i] = f"$${tex}$$" if display else f"${tex}$"
    return "".join(parts)


_ARRAY = re.compile(r"\$\$?\s*\\begin\{array\}\{[^{}]*\}(.*?)\\end\{array\}\s*\$?\$", re.S)


def _array_table(m) -> str:
    """A '\\begin{array}{|c|c|}…\\hline' grid (number puzzles, data tables) becomes a real Word table:
    LibreOffice cannot import a ruled OMML matrix and prints '¿' for it."""
    body = m.group(1).replace("\\hline", "")
    rows = [r for r in re.split(r"\\\\", body) if r.strip()]
    if not rows or any("\\begin" in r for r in rows):
        return m.group(0)

    def cell(c):
        c = c.strip()
        return f"${c}$" if re.search(r"[\\^_{}]", c) else c.replace("|", "\\|")
    grid = [[cell(c) for c in r.split("&")] for r in rows]
    n = max(len(r) for r in grid)
    lines = ["| " + " | ".join(r + [""] * (n - len(r))) + " |" for r in grid]
    lines.insert(1, "|" + "---|" * n)
    return "\n\n" + "\n".join(lines) + "\n\n"


def _table_gaps(md: str) -> str:
    """Pipe tables need a blank line before and after them (the HTML renderer does not)."""
    md = re.sub(r"(?m)^([^|\n].*\S.*)\n(?=[ \t]*\|)", r"\1\n\n", md)
    return re.sub(r"(?m)^([ \t]*\|.*\|[ \t]*)\n(?=[ \t]*[^|\s])", r"\1\n\n", md)


def _text(md: str, media: _Media, limit: int = 34) -> str:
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
    md = _ARRAY.sub(_array_table, md)
    md = _fix_math(md, limit)
    md = _escape_stars(md)
    md = _table_gaps(md)
    md = _U.sub(lambda m: f"[{m.group(1)}]{{.underline}}", md)
    md = _TAGS.sub("", md)
    return md.strip()


def _img(svg: str, media: _Media, max_mm: float = _COL_MM - 4, max_h_mm: float = 62) -> str:
    """Same printed size as the PDF (1 px = 0.265 mm), capped to the column width and a sane height."""
    w_px, h_px = _svg_w(svg), _svg_h(svg)
    w_mm = min(max_mm, w_px * _PX_MM)
    if h_px and w_mm * h_px / w_px > max_h_mm:
        w_mm = max_h_mm * w_px / h_px
    p = media.png(svg, scale=3.0)
    return f"![]({p}){{width={w_mm:.1f}mm}}" if p else "*[figure unavailable]*"


def _div(style: str, body: str) -> list[str]:
    """A paragraph in a named Word style (pandoc custom-style); options are regrouped into tables afterwards."""
    return [f'::: {{custom-style="{style}"}}', body, ":::", ""]


def build_markdown(paper: Paper, variant: str, media: _Media) -> str:
    out = [f"# {paper.title}", "", f"**{VARIANTS[variant]}**", "",
           '::: {custom-style="Meta"}',
           "Physics 1–30 · Chemistry 31–60 · English 61–70 · Logical Reasoning 71–90 · Mathematics 91–130 · "
           "Bonus 131–142 · Time: 3 hrs · +3/−1", ":::", ""]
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
            out += [""] + _div("Section Heading", "**Bonus Questions (131 – 142)**")
        elif paper.show_section_headers and q.section != prev and not q.bonus:
            out += [""] + _div("Section Heading", f"**{SECTION_TITLES[q.section]}**")
        prev = q.section
        if q.passage and (q.group or q.number) not in seen:
            seen.add(q.group or q.number)
            out += ["*Read the passage and answer the question(s) that follow.*", "", _text(q.passage, media), ""]
        out.append(f"**{q.number}.** {_text(q.stem, media)}")
        out.append("")
        if q.figure_svg:
            out += _div("Figure", _img(q.figure_svg, media))
        if q.option_svgs:
            row = labelled_row(q.option_svgs, max(_svg_w(s) for s in q.option_svgs),
                               max(_svg_h(s) for s in q.option_svgs), [f"({L})" for L in LETTERS])
            out += _div("Figure", _img(row, media, max_h_mm=45))
            if any(q.options):
                for L, o in zip(LETTERS, q.options):
                    out += _div("Option 4", f"({L}) {_text(o, media)}")
        else:
            cols = option_layout(q)
            for L, o in zip(LETTERS, q.options):
                out += _div(f"Option {cols}", f"({L}) {_text(o, media, 18 if cols == 2 else 34)}")
        if variant == "solutions":
            out += [f"**Correct Option:** {LETTERS[q.answer]}", "", "**Solution:**", "", _text(q.solution, media), ""]
        out.append("")
    return "\n".join(out)


# ------------------------------------------------------------------ post-processing of pandoc's output
_THEME_ATTRS = ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme")
_FONT = "Times New Roman"


def _set_fonts(rpr, size_pt: float | None = None) -> None:
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for a in _THEME_ATTRS:
        rf.attrib.pop(qn(a), None)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), _FONT)
    if size_pt is not None:
        for tag in ("w:sz", "w:szCs"):
            el = rpr.find(qn(tag))
            if el is None:
                el = OxmlElement(tag)
                rpr.append(el)
            el.set(qn("w:val"), str(int(round(size_pt * 2))))


def _styles(doc) -> None:
    """One font and one body size everywhere. pandoc's reference styles name *theme* fonts (Aptos / Calibri),
    which win over a plain font name, and its document default is 12 pt: that default is what equations,
    table cells and headers fell back to, hence the mixed sizes."""
    st_el = doc.styles.element
    defaults = st_el.find(qn("w:docDefaults"))
    rpr = defaults.find(qn("w:rPrDefault")).find(qn("w:rPr"))
    _set_fonts(rpr, _BODY_PT)
    ppr_def = defaults.find(qn("w:pPrDefault"))
    if ppr_def is not None:
        sp = ppr_def.find(".//" + qn("w:spacing"))
        if sp is not None:
            sp.set(qn("w:after"), "0")
    for rf in st_el.iter(qn("w:rFonts")):  # no style may point back at a theme font
        for a in _THEME_ATTRS:
            rf.attrib.pop(qn(a), None)
    names = {s.name: s for s in doc.styles}

    def para(name, size=_BODY_PT, before=0, after=3, bold=None, align=None, keep=False, indent_mm=None):
        st = names.get(name)
        if st is None:
            return
        st.font.name = _FONT
        st.font.size = Pt(size)
        st.font.color.rgb = RGBColor(0x11, 0x11, 0x11)
        if bold is not None:
            st.font.bold = bold
        pf = st.paragraph_format
        pf.space_before, pf.space_after = Pt(before), Pt(after)
        pf.line_spacing = 1.0
        if align is not None:
            pf.alignment = align
        if keep:
            pf.keep_with_next = True
        if indent_mm is not None:
            pf.left_indent, pf.first_line_indent = Mm(indent_mm), -Mm(indent_mm)

    para("Normal", after=0)
    for n in ("Body Text", "First Paragraph"):
        para(n)
    para("Compact", after=0)
    para("Title", 15, after=2, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    para("Heading 1", 15, before=2, after=2, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, keep=True)
    para("Section Heading", 11, before=6, after=4, align=WD_ALIGN_PARAGRAPH.CENTER, keep=True)
    para("Figure", before=2, after=3, align=WD_ALIGN_PARAGRAPH.CENTER, keep=True)
    para("Meta", 8.8, after=4, align=WD_ALIGN_PARAGRAPH.CENTER)
    para("Option 1", after=1, indent_mm=6)
    for n in ("Option 2", "Option 4"):
        para(n, after=1)
    for n in ("Header", "Footer"):
        if n in names:
            names[n].font.name = _FONT


def _upright_math(root) -> None:
    """\\mathrm / \\text runs (units, chemical formulae, subscripts like 'max') -> OMML 'normal text'.
    texmath marks them m:sty=p, which Word honours but LibreOffice ignores (it set 'N m' and 'max' in italics,
    one letter per run, with gaps). m:nor is honoured by both; adjacent runs are merged into one."""
    def is_p(r):
        rpr = r.find(qn("m:rPr"))
        sty = rpr.find(qn("m:sty")) if rpr is not None else None
        return sty is not None and sty.get(qn("m:val")) == "p", rpr

    def txt(r):
        t = r.find(qn("m:t"))
        return t.text or "" if t is not None else ""

    def nor(r):
        rpr = r.find(qn("m:rPr"))
        return rpr is not None and rpr.find(qn("m:nor")) is not None

    runs = list(root.iter(qn("m:r")))
    for r in runs:
        upright, rpr = is_p(r)
        if upright and re.search(r"[^\W\d_]", txt(r)) and not nor(r):
            rpr.insert(0, OxmlElement("m:nor"))
    for r in runs:  # a thin space between two upright runs (\\mathrm{N\\,m}) joins them
        if r.getparent() is None or nor(r) or not is_p(r)[0] or txt(r).strip():
            continue
        prev, nxt = r.getprevious(), r.getnext()
        if prev is not None and nxt is not None and prev.tag == nxt.tag == qn("m:r") and nor(prev) and nor(nxt):
            r.find(qn("m:rPr")).insert(0, OxmlElement("m:nor"))
    for r in runs:
        if r.getparent() is None or not nor(r):
            continue
        t = r.find(qn("m:t"))
        nxt = r.getnext()
        while nxt is not None and nxt.tag == qn("m:r") and nor(nxt) and nxt.find(qn("m:t")) is not None:
            t.text = (t.text or "") + (nxt.find(qn("m:t")).text or "")
            nxt.getparent().remove(nxt)
            nxt = r.getnext()
        if t.text and t.text != t.text.strip():
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


_BINARY = set("+-−=<>×·÷±∓")


def _lone_operators(root) -> None:
    """Na^+, F^-, [Fe(CN)_6]^{4-}: a sign that ends a script (or an equation) has no right operand, and
    LibreOffice prints '¿' after it. As normal text it needs none; Word renders it the same."""
    for r in list(root.iter(qn("m:r"))):
        t = r.find(qn("m:t"))
        if t is None or not t.text or set(t.text.strip()) - _BINARY or not t.text.strip():
            continue
        nxt = r.getnext()
        while nxt is not None and nxt.tag in (qn("m:ctrlPr"), qn("w:bookmarkEnd")):
            nxt = nxt.getnext()
        if nxt is not None:
            continue
        rpr = r.find(qn("m:rPr"))
        if rpr is None:
            rpr = OxmlElement("m:rPr")
            r.insert(0, rpr)
        if rpr.find(qn("m:nor")) is None:
            rpr.insert(0, OxmlElement("m:nor"))
        if rpr.find(qn("m:sty")) is None:
            sty = OxmlElement("m:sty")
            sty.set(qn("m:val"), "p")
            rpr.append(sty)


_OPEN, _CLOSE = "([{", ")]}"


def _as_text(r) -> None:
    rpr = r.find(qn("m:rPr"))
    if rpr is None:
        rpr = OxmlElement("m:rPr")
        r.insert(0, rpr)
    if rpr.find(qn("m:nor")) is None:
        rpr.insert(0, OxmlElement("m:nor"))


def _brackets(root) -> None:
    """Half-open intervals '[1, ∞)' and a ']' that texmath parks alone in a script base are unmatched
    brackets to LibreOffice, which then drops the whole formula ('¿'). Within each OMML container whose bare
    bracket runs do not pair up, set them as normal text; balanced ones keep their maths glyphs.
    '∖' (set minus) is imported as StarMath's escape character '\\' and gets the same treatment."""
    parents = {}
    for r in root.iter(qn("m:r")):
        t = r.find(qn("m:t"))
        if t is None or not t.text:
            continue
        txt = t.text.strip()
        if txt in ("∖", "\\"):  # LibreOffice reads U+2216 as a backslash even in text; ⧵ looks the same
            t.text = t.text.replace("∖", "⧵").replace("\\", "⧵")
            _as_text(r)
        elif txt in ("|", "∣"):  # an evaluation bar '\\big|_0^a' or a divider: StarMath's '|' wants operands
            _as_text(r)
        elif len(txt) == 1 and txt in _OPEN + _CLOSE:
            parents.setdefault(r.getparent(), []).append((r, txt))
    for runs in parents.values():
        if not any(c in "[]{}" for _, c in runs):
            continue  # LibreOffice escapes a stray '(' or ')' by itself (and shows '\\(' if it is text)
        stack, ok = [], True
        for _, c in runs:
            if c in _OPEN:
                stack.append(c)
            elif not stack or _OPEN.index(stack.pop()) != _CLOSE.index(c):
                ok = False
                break
        if not ok or stack:
            for r, c in runs:
                if c in "[]{}":
                    _as_text(r)


def _pstyle(el) -> str | None:
    if el.tag != qn("w:p"):
        return None
    ps = el.find(qn("w:pPr") + "/" + qn("w:pStyle"))
    return ps.get(qn("w:val")) if ps is not None else None


def _tbl_props(tbl, width_mm: float | None, borders: bool, center: bool = False) -> None:
    tpr = tbl.find(qn("w:tblPr"))
    for tag in ("w:tblW", "w:tblBorders", "w:tblLayout", "w:tblCellMar", "w:jc", "w:tblInd", "w:tblLook"):
        for el in tpr.findall(qn(tag)):
            tpr.remove(el)
    w = OxmlElement("w:tblW")
    if width_mm:
        w.set(qn("w:w"), str(int(Mm(width_mm).twips)))
        w.set(qn("w:type"), "dxa")
    else:
        w.set(qn("w:w"), "0")
        w.set(qn("w:type"), "auto")
    tpr.append(w)
    if center:
        jc = OxmlElement("w:jc")
        jc.set(qn("w:val"), "center")
        tpr.append(jc)
    bd = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{side}")
        if borders:
            for k, v in (("val", "single"), ("sz", "4"), ("space", "0"), ("color", "666666")):
                e.set(qn(f"w:{k}"), v)
        else:
            e.set(qn("w:val"), "nil")
        bd.append(e)
    tpr.append(bd)
    if width_mm:
        lay = OxmlElement("w:tblLayout")
        lay.set(qn("w:type"), "fixed")
        tpr.append(lay)
    mar = OxmlElement("w:tblCellMar")
    pad = 57 if borders else 0  # ~1 mm
    for side, v in (("top", pad // 2), ("left", pad), ("bottom", pad // 2), ("right", max(pad, 85))):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:w"), str(v))
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    tpr.append(mar)


def _option_tables(doc, col_mm: float) -> None:
    """Options were laid out with runs of spaces, so a long option wrapped and left '(D)' alone at a line end.
    Put them in a borderless fixed grid instead: 4 across, 2x2, or stacked (the PDF's option_layout)."""
    body = doc.element.body
    kids = list(body)
    i = 0
    while i < len(kids):
        st = _pstyle(kids[i])
        m = re.fullmatch(r"Option([24])", st or "")
        if not m:
            i += 1
            continue
        n = int(m.group(1))
        j = i
        while j < len(kids) and _pstyle(kids[j]) == st and j - i < 4:
            j += 1
        opts = kids[i:j]
        prev = opts[0].getprevious()
        rows = (len(opts) + n - 1) // n
        table = doc.add_table(rows=rows, cols=n)
        tbl = table._tbl
        cw = col_mm / n
        _tbl_props(tbl, col_mm, borders=False)
        grid = tbl.find(qn("w:tblGrid"))
        for gc in grid.findall(qn("w:gridCol")):
            gc.set(qn("w:w"), str(int(Mm(cw).twips)))
        opts[0].addprevious(tbl)
        for k, op in enumerate(opts):
            cell = table.cell(k // n, k % n)
            cell.width = Mm(cw)
            tc = cell._tc
            for p_ in tc.findall(qn("w:p")):
                tc.remove(p_)
            tc.append(op)
        for c in table._cells:  # every cell needs a paragraph, even an empty trailing one
            if c._tc.find(qn("w:p")) is None:
                c._tc.append(OxmlElement("w:p"))
        for tr in tbl.findall(qn("w:tr")):
            trpr = tr.get_or_add_trPr()
            trpr.append(OxmlElement("w:cantSplit"))
        if prev is not None and prev.tag == qn("w:p"):  # keep the stem (or figure) with its options
            ppr = prev.get_or_add_pPr()
            if ppr.find(qn("w:keepNext")) is None:
                ppr.append(OxmlElement("w:keepNext"))
        i = j


def _content_tables(doc, col_mm: float | None) -> None:
    """Match-the-column lists and the answer key: thin ruled grid (pandoc leaves them borderless)."""
    for tbl in doc.element.body.iter(qn("w:tbl")):
        tpr = tbl.find(qn("w:tblPr"))
        ps = tpr.find(qn("w:tblStyle")) if tpr is not None else None
        if ps is not None and ps.get(qn("w:val")) == "Table":
            width = col_mm or _TEXT_MM
            _tbl_props(tbl, width, borders=True)
            grid = tbl.find(qn("w:tblGrid"))
            cols = grid.findall(qn("w:gridCol")) if grid is not None else []
            for gc in cols:
                gc.set(qn("w:w"), str(int(Mm(width / len(cols)).twips)))
            for tc in tbl.iter(qn("w:tc")):
                tcpr = tc.find(qn("w:tcPr"))
                if tcpr is not None:
                    for w_ in tcpr.findall(qn("w:tcW")):
                        tcpr.remove(w_)
            for p_ in tbl.iter(qn("w:p")):
                pp = p_.find(qn("w:pPr"))
                if pp is not None and pp.find(qn("w:keepNext")) is None:
                    pp.append(OxmlElement("w:keepNext"))  # a short list should not break across columns


def _clean_images(doc) -> None:
    """pandoc stores the temporary PNG path as the picture's description."""
    for el in doc.element.body.iter(qn("pic:cNvPr"), qn("wp:docPr")):
        if el.get("descr", "").startswith(("/", tempfile.gettempdir())):
            el.set("descr", "Figure")


def _polish(docx_path: Path, two_col: bool) -> None:
    doc = Document(str(docx_path))
    _styles(doc)
    _upright_math(doc.element.body)
    _lone_operators(doc.element.body)
    _brackets(doc.element.body)
    if two_col:
        _option_tables(doc, _COL_MM)
    _content_tables(doc, _COL_MM if two_col else None)
    _clean_images(doc)
    doc.save(str(docx_path))


def _two_columns(docx_path: Path, title_paras: int = 3) -> None:
    doc = Document(str(docx_path))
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
            md, "docx", format="markdown+tex_math_dollars+pipe_tables+bracketed_spans+native_divs+hard_line_breaks"
            "-implicit_figures-fancy_lists",
            outputfile=str(dest), extra_args=["--resource-path", tmp],
        )
    two_col = variant != "answer_key"
    _polish(dest, two_col)
    if two_col:
        _two_columns(dest)
    else:
        doc = Document(str(dest))
        for p in doc.paragraphs[:3]:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        final = doc.element.body.find(qn("w:sectPr"))  # pandoc leaves no page size: Letter in LibreOffice
        if final is None:
            final = OxmlElement("w:sectPr")
            doc.element.body.append(final)
        for el in list(final):
            if el.tag in (qn("w:pgSz"), qn("w:pgMar")):
                final.remove(el)
        _page(final)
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

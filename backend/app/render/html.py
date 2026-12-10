"""Paper -> HTML (two-column, KaTeX) for the three variants."""
from __future__ import annotations

import re
from html import escape

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markdown_it import MarkdownIt
from mdit_py_plugins.dollarmath import dollarmath_plugin

from .. import config
from ..figures.chem_rdkit import PLACEHOLDER, smiles_svg
from ..models import LETTERS, SECTION_TITLES, Paper, Question
from . import brand as branding

VARIANTS = {
    "question_paper": "Question Paper",
    "answer_key": "Answer Key",
    "solutions": "Question Paper with Solutions",
}

_md = MarkdownIt("commonmark", {"html": True, "breaks": True}).enable("table").use(dollarmath_plugin, double_inline=True)
_env = Environment(loader=FileSystemLoader(str(config.TEMPLATE_DIR)), autoescape=select_autoescape(["html"]))

_TAG = re.compile(r"<[^>]+>")
_TEX_CMD = re.compile(r"\\[a-zA-Z]+")
_TEX_LAYOUT = re.compile(r"\\(?:[,;:! ]|q?quad\b|text|mathrm|mathbf|mathit|operatorname|left|right|displaystyle|dfrac|frac)")


_MATH_SPLIT = re.compile(r"(\$\$.*?\$\$|\$[^$]*\$)", re.S)


def _escape_stars(text: str) -> str:
    """Markdown clean-up shared by the HTML and DOCX renderers (outside math only):
    - a lone '*' between operands is multiplication, not emphasis ('**bold**' is kept);
    - a literal backslash-n left by double-escaped JSON is a line break;
    - a line starting 'N.' keeps its own number (markdown would renumber '1. ... 6.' into '1. 2.')."""
    parts = _MATH_SPLIT.split(text)
    for i in range(0, len(parts), 2):  # even indices are outside math
        parts[i] = re.sub(r"(?<=[\w)\]])\s*(?<!\*)\*(?!\*)\s*(?=[\w(\[])", " × ", parts[i])
        parts[i] = re.sub(r"\\\\[ \t]*(\n|$)", "\n", parts[i])  # LaTeX-style line breaks outside math
        parts[i] = parts[i].replace("\\n", "\n")
        parts[i] = re.sub(r"(?m)^([ \t]*\d{1,2})\.(?=[ \t])", r"\1\\.", parts[i])
    return "".join(parts)


def md(text: str | None, inline: bool = False) -> str:
    """Markdown + $math$ -> HTML; chemistry placeholders become inline SVG structures."""
    if not text:
        return ""
    structures: list[str] = []

    def keep(m):
        structures.append(m.group(1))
        return f"SMILESTOKEN{len(structures) - 1}X"

    text = PLACEHOLDER.sub(keep, text)
    text = _escape_stars(text)
    html = _md.renderInline(text) if inline else _md.render(text)
    for i, sm in enumerate(structures):
        svg = smiles_svg(sm) or f"<code>{escape(sm)}</code>"
        html = html.replace(f"SMILESTOKEN{i}X", f'<span class="chem">{svg}</span>')
    return html


def visual_len(text: str) -> int:
    """Approximate rendered width of an option in characters (LaTeX commands count little)."""
    t = PLACEHOLDER.sub("x" * 14, text)
    t = _TEX_LAYOUT.sub("", t)  # spacing / font commands take no width
    t = _TEX_CMD.sub("x", t)  # a symbol command (\\Delta, \\alpha, \\times) prints one glyph
    t = re.sub(r"[{}$^_]", "", t)
    t = _TAG.sub("", t).strip()
    return round(len(t) + 0.45 * sum(c.isupper() for c in t))  # capitals print wider (letter codes: JDYXQO)


def option_layout(q: Question) -> int:
    """Columns for the options grid: 4 (one row), 2 (2x2) or 1 (stacked), like the reference papers."""
    if q.option_svgs:
        return 4 if sum(_svg_width(s) for s in q.option_svgs) <= 220 else 2
    if any(PLACEHOLDER.search(o) for o in q.options):
        return 2
    lens = [visual_len(o) for o in q.options]
    n = max(lens)
    if n <= 10 and sum(lens) <= 28:
        return 4
    if n <= 30:
        return 2
    return 1


def _svg_width(svg: str) -> float:
    m = re.search(r'width="([\d.]+)', svg)
    return float(m.group(1)) if m else 120


def _scale_svg(svg: str, max_w: float) -> str:
    """Cap an SVG's displayed width (keeps the aspect ratio)."""
    m = re.search(r'width="([\d.]+)[a-z]*"\s+height="([\d.]+)[a-z]*"', svg)
    if not m:
        return svg
    w, h = float(m.group(1)), float(m.group(2))
    if w <= max_w:
        return svg
    k = max_w / w
    return svg.replace(m.group(0), f'width="{w * k:.1f}" height="{h * k:.1f}"', 1)


def build_context(paper: Paper, variant: str, katex_base: str | None = None) -> dict:
    items = []
    seen_groups = set()
    prev_section = None
    for q in paper.questions:
        header = None
        if q.number == 131:
            header = "Bonus Questions (131 – 142)"
        elif paper.show_section_headers and q.section != prev_section and not q.bonus:
            header = SECTION_TITLES[q.section]
        prev_section = q.section
        passage = None
        if q.passage and (q.group or q.number) not in seen_groups:
            passage = md(q.passage)
            seen_groups.add(q.group or q.number)
        items.append(
            {
                "n": q.number,
                "header": header,
                "passage": passage,
                "stem": md(q.stem),
                "figure": _scale_svg(q.figure_svg, 320) if q.figure_svg else None,
                "options": [md(o, inline=True) for o in q.options],
                "option_svgs": [_scale_svg(s, 150) for s in q.option_svgs] if q.option_svgs else None,
                "cols": option_layout(q),
                "answer": LETTERS[q.answer],
                "solution": md(q.solution),
            }
        )
    ctx = branding.make_ctx(paper, VARIANTS[variant])
    b = paper.brand
    screen = katex_base is not None  # browser preview: print header/footer templates don't show on screen
    return {
        "paper": paper,
        "brand": {
            "masthead": branding.masthead_html(b),
            # print: stamped onto every PDF page afterwards (render/pdf.py); a fixed layer only repeats on screen
            "watermark": branding.watermark_svg(b) if screen else "",
            "header": branding.band_html(b.header if b else branding.PLAIN_HEADER, b, ctx, False, "header") if screen else "",
            "footer": branding.band_html(b.footer if b else branding.PLAIN_FOOTER, b, ctx, False, "footer") if screen else "",
        },
        "variant": variant,
        "variant_title": VARIANTS[variant],
        "items": items,
        "katex": katex_base or (config.STATIC_DIR / "katex").as_uri(),
        "key_rows": [items[i : i + 10] for i in range(0, len(items), 10)],
    }


def render_html(paper: Paper, variant: str, katex_base: str | None = None) -> str:
    tpl = _env.get_template("paper.html.j2")
    return tpl.render(**build_context(paper, variant, katex_base))

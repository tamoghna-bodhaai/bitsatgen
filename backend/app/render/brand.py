"""Institute branding shared by the HTML/PDF and DOCX renderers.

A brand places content in the standard positions of a printed paper:
  - a first-page masthead (logo left / centred / right of the institute name, or text only);
  - a running header and footer, each with left / centre / right slots;
  - a watermark behind the text (diagonal, horizontal or tiled; text or logo).
Templates are presets of those positions; every slot stays editable.
"""
from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass
from datetime import datetime
from html import escape

from ..models import Band, Brand, Paper, Question, SlotContent, Watermark

SERIF = "'Times New Roman','Liberation Serif','DejaVu Serif',serif"
PAGE_W_PT, PAGE_H_PT = 595.0, 842.0  # A4

SLOT_LABELS: dict[str, str] = {
    "none": "Empty",
    "logo": "Logo",
    "institute": "Institute name",
    "logo_institute": "Logo and institute name",
    "tagline": "Second line",
    "institute_tagline": "Institute name and second line",
    "logo_institute_tagline": "Logo, institute name and second line",
    "paper_title": "Paper title",
    "variant": "Version (e.g. Answer key)",
    "custom": "Custom text",
    "page": "Page number",
    "date": "Date",
}
MASTHEAD_LABELS = {
    "none": "None",
    "logo_left": "Logo left of name",
    "logo_center": "Logo centred above name",
    "logo_right": "Logo right of name",
    "text_only": "Name only, centred",
}


LOGO_SLOTS = frozenset({"logo", "logo_institute", "logo_institute_tagline"})
NAME_SLOTS = frozenset({"institute", "logo_institute", "institute_tagline", "logo_institute_tagline"})
TAGLINE_SLOTS = frozenset({"tagline", "institute_tagline", "logo_institute_tagline"})


def _band(left="none", center="none", right="none", custom_text="", rule=True) -> dict:
    return {"left": left, "center": center, "right": right, "custom_text": custom_text, "rule": rule}


TEMPLATES: dict[str, dict] = {
    "classic_center": {
        "label": "Classic, centred",
        "description": "Logo centred above the institute name on page 1; institute and page number in the footer; diagonal watermark.",
        "masthead": "logo_center",
        "header": _band(rule=False),
        "footer": _band("institute", "none", "page"),
        "watermark": {"kind": "text", "text": "", "placement": "diagonal", "opacity": 0.07, "size": "medium"},
    },
    "letterhead_left": {
        "label": "Letterhead, logo left",
        "description": "Logo and name on the left of page 1; paper title at the top right of every page.",
        "masthead": "logo_left",
        "header": _band("none", "none", "paper_title"),
        "footer": _band("institute", "none", "page"),
        "watermark": {"kind": "none"},
    },
    "letterhead_right": {
        "label": "Letterhead, logo right",
        "description": "Name and logo on the right of page 1; paper title at the top left of every page.",
        "masthead": "logo_right",
        "header": _band("paper_title", "none", "none"),
        "footer": _band("page", "none", "institute"),
        "watermark": {"kind": "none"},
    },
    "split_band": {
        "label": "Running band",
        "description": "Logo and name at the top left of every page, title and version at the top right; a custom note in the footer.",
        "masthead": "none",
        "header": _band("logo_institute", "none", "variant"),
        "footer": _band("custom", "none", "page", custom_text="Confidential: not for circulation"),
        "watermark": {"kind": "none"},
    },
    "minimal": {
        "label": "Minimal",
        "description": "Institute name only on page 1; footer with institute, page and date; faint logo in the centre.",
        "masthead": "text_only",
        "header": _band(rule=False),
        "footer": _band("institute", "page", "date", rule=False),
        "watermark": {"kind": "logo", "text": "", "placement": "horizontal", "opacity": 0.06, "size": "large"},
    },
    "plain": {
        "label": "Plain",
        "description": "No institute marks: paper title and page number in the footer, as unbranded papers print.",
        "masthead": "none",
        "header": _band(rule=False),
        "footer": _band("paper_title", "none", "page", rule=False),
        "watermark": {"kind": "none"},
    },
}

PLAIN_HEADER = Band(**TEMPLATES["plain"]["header"])
PLAIN_FOOTER = Band(**TEMPLATES["plain"]["footer"])


def catalogue() -> dict:
    """Everything the brand editor needs to build its pickers."""
    return {
        "templates": [{"id": k, **v} for k, v in TEMPLATES.items()],
        "slots": [{"id": k, "label": v} for k, v in SLOT_LABELS.items()],
        "mastheads": [{"id": k, "label": v} for k, v in MASTHEAD_LABELS.items()],
    }


# ------------------------------------------------------------------ context
@dataclass
class Ctx:
    title: str
    variant_title: str
    date: str


def make_ctx(paper: Paper, variant_title: str) -> Ctx:
    try:
        d = datetime.fromisoformat(paper.created_at)
    except ValueError:
        d = datetime.now()
    return Ctx(paper.title, variant_title, f"{d.day} {d:%B %Y}")


def _has_logo(brand: Brand | None) -> bool:
    return bool(brand and brand.logo)


def band_has_logo(brand: Brand | None, band: Band) -> bool:
    return _has_logo(brand) and any(s in LOGO_SLOTS for s in band.slots())


def watermark_text(brand: Brand) -> str:
    return brand.watermark.text.strip() or brand.institute.strip() or brand.name


# ------------------------------------------------------------------ HTML slots (PDF header/footer templates and screen preview)
def slot_html(content: SlotContent, brand: Brand | None, band: Band, ctx: Ctx, pdf: bool, logo_mm: float = 7) -> str:
    inst = escape(brand.institute) if brand else ""
    accent = brand.accent if brand else "#111111"
    logo = f'<img src="{brand.logo}" style="height:{logo_mm}mm;width:auto;vertical-align:middle">' if _has_logo(brand) else ""
    if content in LOGO_SLOTS | NAME_SLOTS | TAGLINE_SLOTS:
        parts = []
        if content in LOGO_SLOTS and logo:
            parts.append(logo)
        text = []
        if content in NAME_SLOTS and inst:
            text.append(f'<b style="color:{accent}">{inst}</b>')
        tag = escape(brand.tagline.strip()) if brand else ""
        if content in TAGLINE_SLOTS and tag:
            text.append(f"<span>{tag}</span>")
        if text:
            parts.append(' <span style="color:#888">&middot;</span> '.join(text))
        if len(parts) < 2:
            return "".join(parts)
        return f'<span style="display:inline-flex;align-items:center;gap:2mm">{"".join(parts)}</span>'
    if content == "paper_title":
        return escape(ctx.title)
    if content == "variant":
        return escape(ctx.variant_title)
    if content == "custom":
        return escape(band.custom_text)
    if content == "date":
        return escape(ctx.date)
    if content == "page":
        if pdf:
            return 'Page <span class="pageNumber"></span> / <span class="totalPages"></span>'
        return "Page 1"
    return ""


def band_html(band: Band, brand: Brand | None, ctx: Ctx, pdf: bool, where: str) -> str:
    """Three-cell row: left / centre / right. `where` is 'header' or 'footer' (rule side)."""
    if band.empty:
        return "<div></div>" if pdf else ""
    cells = "".join(
        f'<div style="flex:1 1 0;min-width:0;text-align:{align};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">'
        f"{slot_html(c, brand, band, ctx, pdf)}</div>"
        for c, align in zip(band.slots(), ("left", "center", "right"))
    )
    accent = brand.accent if brand else "#444444"
    rule = f"border-{'bottom' if where == 'header' else 'top'}:0.6pt solid {accent};" if band.rule else ""
    pad = "padding-bottom:1.5mm;" if where == "header" else "padding-top:1.5mm;"
    inner = (f'<div style="display:flex;align-items:center;gap:4mm;{rule}{pad if band.rule else ""}">{cells}</div>')
    if not pdf:
        return f'<div class="brand-band brand-{where}">{inner}</div>'
    # Chromium header/footer templates: own font-size, colours only print with color-adjust exact.
    return (f'<div style="width:100%;padding:0 11mm;font-size:7.5pt;font-family:{SERIF};color:#444;'
            f'-webkit-print-color-adjust:exact;print-color-adjust:exact">{inner}</div>')


def pdf_layout(brand: Brand | None, ctx: Ctx) -> tuple[str, str, dict]:
    """(header_template, footer_template, margins) for Playwright's page.pdf()."""
    header = brand.header if brand else PLAIN_HEADER
    footer = brand.footer if brand else PLAIN_FOOTER
    top = 12.0 if header.empty else (21.0 if band_has_logo(brand, header) else 17.0)
    bottom = 14.0 if footer.empty or not band_has_logo(brand, footer) else 19.0
    if not footer.empty and footer.rule:
        bottom += 1.5
    margins = {"top": f"{top:g}mm", "bottom": f"{bottom:g}mm", "left": "11mm", "right": "11mm"}
    head = band_html(header, brand, ctx, True, "header")
    if not header.empty:  # template boxes start at the page edge: push the band down into the margin
        head = head.replace("width:100%;", "width:100%;padding-top:6mm;", 1)
    foot = band_html(footer, brand, ctx, True, "footer")
    if not footer.empty:
        foot = foot.replace("width:100%;", "width:100%;padding-bottom:4mm;", 1)
    return head, foot, margins


# ------------------------------------------------------------------ masthead (first page)
def masthead_html(brand: Brand | None) -> str:
    if not brand or brand.masthead == "none" or not (brand.institute or brand.logo):
        return ""
    mode = brand.masthead
    logo = (f'<img class="bm-logo" src="{brand.logo}" alt="">'
            if brand.logo and mode != "text_only" else "")
    text = '<div class="bm-text">'
    if brand.institute:
        text += f'<div class="bm-inst">{escape(brand.institute)}</div>'
    if brand.tagline:
        text += f'<div class="bm-tag">{escape(brand.tagline)}</div>'
    text += "</div>"
    return f'<div class="bm bm-{mode}" style="--accent:{brand.accent}">{logo}{text}</div>'


# ------------------------------------------------------------------ watermark
_SIZE_TEXT = {"small": 48, "medium": 72, "large": 100}
_SIZE_TEXT_TILED = {"small": 20, "medium": 28, "large": 38}
_SIZE_LOGO = {"small": 170, "medium": 260, "large": 380}
_SIZE_LOGO_TILED = {"small": 80, "medium": 110, "large": 150}


def _text_el(text: str, x: float, y: float, fs: float, angle: float, color: str) -> str:
    rot = f' transform="rotate({angle:.0f} {x:.1f} {y:.1f})"' if angle else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="middle" dominant-baseline="central" font-family="{SERIF}" '
            f'font-weight="bold" font-size="{fs:.1f}" fill="{color}"{rot}>{escape(text)}</text>')


def _image_el(href: str, x: float, y: float, w: float, angle: float) -> str:
    rot = f' transform="rotate({angle:.0f} {x:.1f} {y:.1f})"' if angle else ""
    return (f'<image href="{href}" xlink:href="{href}" x="{x - w / 2:.1f}" y="{y - w / 2:.1f}" width="{w:.1f}" '
            f'height="{w:.1f}" preserveAspectRatio="xMidYMid meet"{rot}/>')


def watermark_svg(brand: Brand | None, logo_href: str | None = None) -> str:
    """A page-sized (A4, pt) SVG of the watermark, transparency baked in; '' when there is none.
    `logo_href` overrides the logo source (the DOCX path passes a PNG data URL cairosvg can read)."""
    if not brand:
        return ""
    wm: Watermark = brand.watermark
    if wm.kind == "none" or (wm.kind == "logo" and not brand.logo):
        return ""
    W, H = PAGE_W_PT, PAGE_H_PT
    angle = {"diagonal": -45.0, "horizontal": 0.0, "tiled": -35.0}[wm.placement]
    els: list[str] = []
    if wm.placement == "tiled":
        points = [(W * (c + 0.5) / 3, H * (r + 0.5) / 5) for r in range(5) for c in range(3)]
    else:
        points = [(W / 2, H / 2)]
    if wm.kind == "text":
        text = watermark_text(brand)
        if not text:
            return ""
        fs = (_SIZE_TEXT_TILED if wm.placement == "tiled" else _SIZE_TEXT)[wm.size]
        room = {"diagonal": 860.0, "horizontal": 520.0, "tiled": 170.0}[wm.placement]
        fs = min(fs, room / (0.62 * max(len(text), 1)))  # keep long names on the page
        els = [_text_el(text, x, y, fs, angle, brand.accent) for x, y in points]
    else:
        w = (_SIZE_LOGO_TILED if wm.placement == "tiled" else _SIZE_LOGO)[wm.size]
        href = logo_href or brand.logo
        els = [_image_el(href, x, y, w, angle if wm.placement != "horizontal" else 0) for x, y in points]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{W:.0f}pt" height="{H:.0f}pt" viewBox="0 0 {W:.0f} {H:.0f}" preserveAspectRatio="xMidYMid meet">'
            f'<g opacity="{wm.opacity:.3f}">{"".join(els)}</g></svg>')


# ------------------------------------------------------------------ logo bytes (DOCX)
_DATA_URL = re.compile(r"^data:image/([a-z+]+);base64,(.*)$", re.S)


def logo_png(brand: Brand | None, height_px: int = 240) -> bytes | None:
    """The logo as PNG bytes (Word can't embed SVG or WebP directly)."""
    if not _has_logo(brand):
        return None
    m = _DATA_URL.match(brand.logo)
    if not m:
        return None
    kind, raw = m.group(1), base64.b64decode(m.group(2))
    try:
        if kind == "png":
            return raw
        if kind == "svg+xml":
            import cairosvg

            return cairosvg.svg2png(bytestring=raw, output_height=height_px)
        from PIL import Image

        out = io.BytesIO()
        Image.open(io.BytesIO(raw)).convert("RGBA").save(out, "PNG")
        return out.getvalue()
    except Exception:  # an unreadable logo must not sink the document
        return None


def logo_png_data_url(brand: Brand | None) -> str | None:
    png = logo_png(brand)
    return "data:image/png;base64," + base64.b64encode(png).decode() if png else None


def watermark_png(brand: Brand | None, scale: float = 1.6) -> bytes | None:
    svg = watermark_svg(brand, logo_href=logo_png_data_url(brand) if brand and brand.watermark.kind == "logo" else None)
    if not svg:
        return None
    import cairosvg

    try:
        return cairosvg.svg2png(bytestring=svg.encode(), scale=scale)
    except Exception:
        return None


# ------------------------------------------------------------------ sample paper (brand editor's sample PDF)
_SAMPLE = [
    ("physics", "A body of mass $2\\,\\text{kg}$ moving at $3\\,\\text{m/s}$ collides head-on and sticks to a body of mass "
     "$1\\,\\text{kg}$ at rest. The loss in kinetic energy is:", ["$3\\,\\text{J}$", "$6\\,\\text{J}$", "$9\\,\\text{J}$", "$1\\,\\text{J}$"]),
    ("physics", "Two resistors of $4\\,\\Omega$ and $12\\,\\Omega$ are connected in parallel across a $6\\,\\text{V}$ battery of "
     "negligible internal resistance. The current drawn from the battery is:", ["$2\\,\\text{A}$", "$0.5\\,\\text{A}$", "$1.5\\,\\text{A}$", "$3\\,\\text{A}$"]),
    ("chemistry", "The hybridisation of the central atom in $\\text{XeF}_4$ is:", ["$sp^3d^2$", "$sp^3d$", "$sp^3$", "$dsp^2$"]),
    ("chemistry", "Which of the following has the highest first ionisation enthalpy?", ["N", "O", "C", "B"]),
    ("english", "Choose the word nearest in meaning to **CANDID**.", ["Frank", "Secretive", "Bright", "Careful"]),
    ("reasoning", "Find the next term of the series: 3, 8, 15, 24, 35, ?", ["48", "46", "44", "50"]),
    ("mathematics", "If $\\displaystyle\\lim_{x\\to 0} \\frac{\\sin 3x}{kx} = 6$, then $k$ equals", ["$\\frac{1}{2}$", "$2$", "$3$", "$18$"]),
    ("mathematics", "The number of real solutions of $x^2 - 5|x| + 6 = 0$ is", ["$4$", "$2$", "$3$", "$1$"]),
]


def sample_paper(title: str = "Sample Practice Paper") -> Paper:
    qs = []
    for i in range(30):
        sec, stem, opts = _SAMPLE[i % len(_SAMPLE)]
        qs.append(Question(number=i + 1, section=sec, topic="Sample", qtype="mcq", difficulty="medium", stem=stem,
                           options=opts, answer=0, solution="Worked solution appears here in the solutions version."))
    return Paper(id="sample", title=title, level="reference", seed=0, questions=qs)

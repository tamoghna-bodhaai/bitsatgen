"""Tiny SVG helpers shared by the figure generators and the renderers."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from html import escape

STROKE = 'stroke="#111" stroke-width="1.6" fill="none" stroke-linecap="round" stroke-linejoin="round"'
FONT = "DejaVu Sans, Arial, sans-serif"


def svg(w: float, h: float, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}" height="{h:g}" '
        f'viewBox="0 0 {w:g} {h:g}">{body}</svg>'
    )


_ATTR = re.compile(r'([\w:-]+)="([^"]*)"')


def _style(extra: str) -> str:
    """Default stroke attributes, overridden by any attribute given in `extra`."""
    attrs = dict(_ATTR.findall(STROKE))
    attrs.update(_ATTR.findall(extra))
    return " ".join(f'{k}="{v}"' for k, v in attrs.items())


def line(x1, y1, x2, y2, extra: str = "") -> str:
    return f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" {_style(extra)}/>'


def rect(x, y, w, h, extra: str = "") -> str:
    return f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" {_style(extra)}/>'


def circle(cx, cy, r, filled: bool = False) -> str:
    fill = "#111" if filled else "none"
    return f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" stroke="#111" stroke-width="1.4" fill="{fill}"/>'


def polygon(points, filled: bool = False, extra: str = "") -> str:
    pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
    fill = "#111" if filled else "none"
    return f'<polygon points="{pts}" stroke="#111" stroke-width="1.6" fill="{fill}" stroke-linejoin="round" {extra}/>'


def text(x, y, s: str, size: float = 14, anchor: str = "middle", extra: str = "") -> str:
    return (
        f'<text x="{x:.2f}" y="{y:.2f}" font-family="{FONT}" font-size="{size:g}" '
        f'text-anchor="{anchor}" dominant-baseline="central" fill="#111" {extra}>{escape(s)}</text>'
    )


def labelled_row(panels: list[str], panel_w: float, panel_h: float, labels: list[str] | None = None, gap: float = 14) -> str:
    """Place inner SVG documents side by side with optional captions below each."""
    cap = 20 if labels else 0
    w = len(panels) * panel_w + (len(panels) - 1) * gap
    body = []
    for i, p in enumerate(panels):
        x = i * (panel_w + gap)
        inner = re.sub(r"^<svg ", f'<svg x="{x:g}" y="0" ', p, count=1)
        body.append(inner)
        if labels:
            body.append(text(x + panel_w / 2, panel_h + 11, labels[i], size=13))
    return svg(w, panel_h + cap, "".join(body))


# ---- sanitising untrusted (LLM-written) SVG -------------------------------------------------

_ALLOWED = {
    "svg", "g", "path", "line", "polyline", "polygon", "rect", "circle", "ellipse", "text", "tspan",
    "defs", "marker", "title", "desc",
}


def sanitize_svg(raw: str, max_bytes: int = 30000) -> str | None:
    """Return a safe, parseable SVG string or None. Drops scripts, foreign content and event handlers."""
    if not raw or len(raw) > max_bytes:
        return None
    raw = raw.strip()
    raw = re.sub(r"^```(?:svg|xml)?\s*|\s*```$", "", raw)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None
    if not root.tag.endswith("svg"):
        return None

    def clean(el: ET.Element) -> bool:
        tag = el.tag.split("}")[-1]
        if tag not in _ALLOWED:
            return False
        for k in list(el.attrib):
            kl = k.lower()
            if kl.startswith("on") or "href" in kl or kl == "style" and "url(" in el.attrib[k]:
                del el.attrib[k]
        for child in list(el):
            if not clean(child):
                el.remove(child)
        return True

    clean(root)
    if "viewBox" not in root.attrib:
        w = re.sub(r"[^\d.]", "", root.attrib.get("width", "300")) or "300"
        h = re.sub(r"[^\d.]", "", root.attrib.get("height", "200")) or "200"
        root.attrib["viewBox"] = f"0 0 {w} {h}"
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    if not root.tag.startswith("{"):
        root.attrib.setdefault("xmlns", "http://www.w3.org/2000/svg")
    else:
        root.attrib.pop("xmlns", None)
    out = ET.tostring(root, encoding="unicode")
    return out if len(root) > 0 else None

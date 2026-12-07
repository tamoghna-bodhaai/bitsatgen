"""Mirror / water image of a character string."""
from __future__ import annotations

import random

from .base import FIG_OPTION_LABELS, FigureItem, place
from .svg import FONT, line, svg

# Characters whose mirror and water images differ from the original (no vertical or horizontal symmetry).
ASYM = "FGJKLNPQRSZ2345679"
SYM_OK = "ABCDEHMTUVWY8"  # fillers to make strings look natural; at least half the string comes from ASYM

CHAR_W = 15
H = 40


def _string(rng: random.Random, difficulty: str) -> str:
    n = {"easy": 4, "medium": 5, "hard": 7}[difficulty]
    chars = [rng.choice(ASYM) for _ in range(max(2, n // 2 + 1))]
    chars += [rng.choice(SYM_OK + ASYM) for _ in range(n - len(chars))]
    rng.shuffle(chars)
    return "".join(chars)


def _render(s: str, mode: str, with_mirror: str | None = None) -> str:
    """mode: normal | mirror (flip left-right) | water (flip top-bottom) | rot (180 deg) | reversed (order only)."""
    w = len(s) * CHAR_W + 24
    if mode == "reversed":
        s, mode = s[::-1], "normal"
    tf = {
        "normal": "",
        "mirror": f'transform="translate({w} 0) scale(-1 1)"',
        "water": f'transform="translate(0 {H}) scale(1 -1)"',
        "rot": f'transform="translate({w} {H}) scale(-1 -1)"',
    }[mode]
    body = (
        f'<g {tf}><text x="12" y="{H / 2 + 1}" font-family="{FONT}" font-weight="bold" font-size="22" '
        f'letter-spacing="1.5" dominant-baseline="central" textLength="{len(s) * CHAR_W}" '
        f'lengthAdjust="spacingAndGlyphs" fill="#111">{s}</text></g>'
    )
    extra_w = 0
    if with_mirror == "right":
        body += line(w + 6, 2, w + 6, H - 2, 'stroke-width="2.5"')
        extra_w = 14
    elif with_mirror == "below":
        body += line(4, H + 4, w - 4, H + 4, 'stroke-width="2.5"')
    return svg(w + extra_w, H + (10 if with_mirror == "below" else 0), body)


def generate(rng: random.Random, difficulty: str = "easy") -> FigureItem:
    s = _string(rng, difficulty)
    kind = rng.choice(["mirror", "mirror", "water"])
    if kind == "mirror":
        correct = "mirror"
        distract = ["water", "rot", "reversed"]
        stem = (
            "Choose the correct mirror image of the given figure, if the mirror is placed vertically to the "
            "right of it (shown by the thick line)."
        )
        why = "In a mirror placed to the right, left and right are interchanged while top and bottom stay the same"
    else:
        correct = "water"
        distract = ["mirror", "rot", "reversed"]
        stem = (
            "Choose the correct water image of the given figure (the water surface is shown by the thick line "
            "below it)."
        )
        why = "In a water image, top and bottom are interchanged while left and right stay the same"
    choices, ans = place(rng, correct, distract)
    return FigureItem(
        topic="Mirror and water images",
        qtype="mirror_image",
        stem=stem,
        figure_svg=_render(s, "normal", with_mirror="right" if kind == "mirror" else "below"),
        options=list(FIG_OPTION_LABELS),
        option_svgs=[_render(s, c) for c in choices],
        answer=ans,
        solution=f"{why}. Every character of {s} is inverted accordingly, which matches option ({'ABCD'[ans]}).",
    )

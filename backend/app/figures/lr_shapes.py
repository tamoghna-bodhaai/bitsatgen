"""Shape-based reasoning items: figure series, odd figure out, pattern completion."""
from __future__ import annotations

import math
import random

from .base import FIG_OPTION_LABELS, FigureItem, place
from .svg import circle, labelled_row, line, polygon, rect, svg, text

BOX = 74


# ---------------------------------------------------------------- figure series
def _series_panel(angle: float, dots: int, filled: bool, corner: int | None, show_q: bool = False) -> str:
    c = BOX / 2
    body = [rect(1, 1, BOX - 2, BOX - 2)]
    if show_q:
        body.append(text(c, c, "?", size=30))
        return svg(BOX, BOX, "".join(body))
    r = 22
    a = math.radians(angle)
    tip = (c + r * math.sin(a), c - 6 - r * math.cos(a))
    base = (c - r * 0.6 * math.sin(a), c - 6 + r * 0.6 * math.cos(a))
    body.append(line(*base, *tip))
    # arrow head
    for da in (150, -150):
        b = math.radians(angle + da)
        body.append(line(*tip, tip[0] + 8 * math.sin(b), tip[1] - 8 * math.cos(b)))
    body.append(circle(*base, 3.2, filled=filled))
    # dots row at the bottom
    for i in range(dots):
        x = c - (dots - 1) * 5 + i * 10
        body.append(circle(x, BOX - 10, 2.6, filled=True))
    if corner is not None:
        cx, cy = [(9, 9), (BOX - 9, 9), (BOX - 9, BOX - 9), (9, BOX - 9)][corner]
        body.append(polygon([(cx - 4, cy + 4), (cx + 4, cy + 4), (cx, cy - 4)], filled=True))
    return svg(BOX, BOX, "".join(body))


def figure_series(rng: random.Random, difficulty: str = "easy") -> FigureItem:
    step = rng.choice([45, 90, -45, -90, 135])
    a0 = rng.choice(range(0, 360, 45))
    use_dots = difficulty != "easy" or rng.random() < 0.5
    use_fill = difficulty == "hard" or (difficulty == "medium" and rng.random() < 0.5)
    use_corner = difficulty == "hard" or rng.random() < 0.4
    d0 = rng.randint(1, 2)
    corner_step = rng.choice([1, -1])
    c0 = rng.randrange(4)

    def state(i):
        return (
            (a0 + step * i) % 360,
            d0 + i if use_dots else 0,
            (i % 2 == 0) if use_fill else False,
            (c0 + corner_step * i) % 4 if use_corner else None,
        )

    panels = [_series_panel(*state(i)) for i in range(4)] + [_series_panel(0, 0, False, None, show_q=True)]
    correct = state(4)
    cands = [
        ((correct[0] + step) % 360, *correct[1:]),
        ((correct[0] - 2 * step) % 360, *correct[1:]),
        ((correct[0] + 180) % 360, *correct[1:]),
        ((correct[0] - step) % 360, *correct[1:]),
        ((correct[0] + 2 * step) % 360, *correct[1:]),
        ((correct[0] + 90) % 360, *correct[1:]),
    ]
    if use_dots:
        cands += [(correct[0], correct[1] + 1, *correct[2:]), (correct[0], correct[1] - 1, *correct[2:])]
    if use_fill:
        cands.append((*correct[:2], not correct[2], correct[3]))
    if use_corner:
        cands.append((*correct[:3], (correct[3] + 2) % 4))
    uniq = []
    for cd in cands:
        if cd != correct and cd not in uniq and cd[1] >= 0:
            uniq.append(cd)
    distract = rng.sample(uniq, 3)
    choices, ans = place(rng, correct, distract)
    rules = [f"the arrow rotates {abs(step)}° {'clockwise' if step > 0 else 'anticlockwise'} at each step"]
    if use_dots:
        rules.append("one dot is added each time")
    if use_fill:
        rules.append("the small circle is alternately shaded and unshaded")
    if use_corner:
        rules.append(f"the small triangle moves one corner {'clockwise' if corner_step > 0 else 'anticlockwise'}")
    return FigureItem(
        topic="Figure series",
        qtype="figure_series",
        stem="Select the figure from the options that will continue the series given in the problem figures.",
        figure_svg=labelled_row(panels, BOX, BOX, gap=6),
        options=list(FIG_OPTION_LABELS),
        option_svgs=[_series_panel(*cd) for cd in choices],
        answer=ans,
        solution="In the series, " + "; ".join(rules) + f". Applying these rules to the fourth figure gives option ({'ABCD'[ans]}).",
    )


# ---------------------------------------------------------------- lattice shapes
Seg = tuple[tuple[int, int], tuple[int, int]]


def _norm(segs) -> frozenset:
    return frozenset(tuple(sorted(s)) for s in segs)


def _rot(segs, k: int, n: int):
    """Rotate lattice segments by k*90 degrees clockwise inside an n x n lattice."""
    def r(p):
        x, y = p
        for _ in range(k % 4):
            x, y = n - y, x
        return (x, y)
    return _norm((r(a), r(b)) for a, b in segs)


def _mirror(segs, n: int):
    return _norm(((n - a[0], a[1]), (n - b[0], b[1])) for a, b in segs)


def _random_glyph(rng: random.Random, n: int, k: int) -> frozenset:
    """Random connected polyline on an n x n lattice with k segments (unit or diagonal steps)."""
    steps = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)]
    p = (rng.randint(0, n), rng.randint(0, n))
    segs = []
    while len(segs) < k:
        dx, dy = rng.choice(steps)
        q = (p[0] + dx, p[1] + dy)
        if 0 <= q[0] <= n and 0 <= q[1] <= n:
            s = tuple(sorted((p, q)))
            if s not in segs:
                segs.append(s)
            p = q
    return _norm(segs)


def _draw_glyph(segs, n: int, size: float = BOX, dot=None, frame: bool = True) -> str:
    pad = 12
    u = (size - 2 * pad) / n
    body = [rect(1, 1, size - 2, size - 2)] if frame else []
    for (x1, y1), (x2, y2) in sorted(segs):
        body.append(line(pad + x1 * u, pad + y1 * u, pad + x2 * u, pad + y2 * u, 'stroke-width="2.2"'))
    if dot is not None:
        body.append(circle(pad + dot[0] * u, pad + dot[1] * u, 3.4, filled=True))
    return svg(size, size, "".join(body))


def _rot_pt(p, k, n):
    x, y = p
    for _ in range(k % 4):
        x, y = n - y, x
    return (x, y)


def odd_figure(rng: random.Random, difficulty: str = "easy") -> FigureItem:
    n = 4
    for _ in range(500):
        k = {"easy": 4, "medium": 5, "hard": 6}[difficulty]
        g = _random_glyph(rng, n, k)
        rots = [_rot(g, i, n) for i in range(4)]
        mir = _mirror(g, n)
        # glyph must be chiral (its mirror is not any rotation) and have 4 distinct rotations
        if len(set(rots)) < 4 or any(mir == r for r in rots):
            continue
        ks = rng.sample(range(4), 3)
        same = [rots[i] for i in ks]
        odd = _rot(mir, rng.randrange(4), n)
        choices, ans = place(rng, odd, same)
        return FigureItem(
            topic="Classification of figures",
            qtype="odd_figure",
            stem="Of the four figures given below, three are alike in some manner and one is different. Select the figure that is different.",
            options=list(FIG_OPTION_LABELS),
            option_svgs=[_draw_glyph(c, n) for c in choices],
            answer=ans,
            solution=(
                f"Three of the figures are the same figure rotated through multiples of 90°. "
                f"Figure ({'ABCD'[ans]}) is the mirror image of that figure, which cannot be obtained by rotation."
            ),
        )
    raise RuntimeError("odd_figure: no chiral glyph")


def pattern_completion(rng: random.Random, difficulty: str = "easy") -> FigureItem:
    """Square with 4-fold rotational symmetry; one quadrant hidden."""
    q = 3  # quadrant lattice size; full lattice 2q
    n = 2 * q
    for _ in range(500):
        k = {"easy": 3, "medium": 4, "hard": 6}[difficulty]
        motif = _random_glyph(rng, q, k)  # in top-left quadrant [0,q]^2
        # No segment may lie along a quadrant boundary or the frame (it would belong to two quadrants).
        if any(a[0] == b[0] and a[0] in (0, q) or a[1] == b[1] and a[1] in (0, q) for a, b in motif):
            continue
        full = set()
        for i in range(4):
            full |= _rot(motif, i, n)
        quads = []
        for qi, (ox, oy) in enumerate([(0, 0), (q, 0), (q, q), (0, q)]):
            segs = _norm(((a[0] - ox, a[1] - oy), (b[0] - ox, b[1] - oy)) for a, b in full
                         if all(ox <= p[0] <= ox + q and oy <= p[1] <= oy + q for p in (a, b)))
            quads.append(segs)
        missing = rng.randrange(4)
        correct = quads[missing]
        if not correct:
            continue
        cands = [_rot(correct, 1, q), _rot(correct, 2, q), _rot(correct, 3, q), _mirror(correct, q),
                 _norm(((a[0], q - a[1]), (b[0], q - b[1])) for a, b in correct)]
        uniq = []
        for c in cands:
            if c != correct and c not in uniq:
                uniq.append(c)
        if len(uniq) < 3:
            continue
        distract = rng.sample(uniq, 3)
        choices, ans = place(rng, correct, distract)
        size = 150
        pad = 10
        u = (size - 2 * pad) / n
        body = [rect(pad, pad, size - 2 * pad, size - 2 * pad)]
        body.append(line(size / 2, pad, size / 2, size - pad, 'stroke-dasharray="2 3" stroke="#888"'))
        body.append(line(pad, size / 2, size - pad, size / 2, 'stroke-dasharray="2 3" stroke="#888"'))
        ox, oy = [(0, 0), (q, 0), (q, q), (0, q)][missing]
        for (x1, y1), (x2, y2) in sorted(full):
            inside = all(ox <= p[0] <= ox + q and oy <= p[1] <= oy + q for p in ((x1, y1), (x2, y2)))
            if not inside:
                body.append(line(pad + x1 * u, pad + y1 * u, pad + x2 * u, pad + y2 * u, 'stroke-width="2.2"'))
        mx, my = pad + ox * u, pad + oy * u
        body.append(f'<rect x="{mx + 2:.2f}" y="{my + 2:.2f}" width="{q * u - 4:.2f}" height="{q * u - 4:.2f}" fill="#fff" stroke="none"/>')
        body.append(text(mx + q * u / 2, my + q * u / 2, "?", size=26))
        fig = svg(size, size, "".join(body))
        return FigureItem(
            topic="Pattern completion",
            qtype="pattern_completion",
            stem="Select the option that will complete the pattern in the problem figure.",
            figure_svg=fig,
            options=list(FIG_OPTION_LABELS),
            option_svgs=[_draw_glyph(c, q, size=78) for c in choices],
            answer=ans,
            solution=(
                "The figure is symmetric under rotation by 90° about its centre: each quarter is the previous "
                f"quarter rotated clockwise. Rotating the neighbouring quarter accordingly gives option ({'ABCD'[ans]})."
            ),
        )
    raise RuntimeError("pattern_completion: could not build distinct options")

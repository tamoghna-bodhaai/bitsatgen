"""Counting figures: count triangles in a line figure. The count is computed by brute force."""
from __future__ import annotations

import itertools
import random

from .base import FigureItem, place
from .svg import line, svg

EPS = 1e-7


def _intersect(s1, s2):
    (x1, y1), (x2, y2) = s1
    (x3, y3), (x4, y4) = s2
    d = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(d) < EPS:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / d
    u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / d
    if -EPS <= t <= 1 + EPS and -EPS <= u <= 1 + EPS:
        return (round(x1 + t * (x2 - x1), 6), round(y1 + t * (y2 - y1), 6))
    return None


def _on_segment(p, s) -> bool:
    (x1, y1), (x2, y2) = s
    cross = (x2 - x1) * (p[1] - y1) - (y2 - y1) * (p[0] - x1)
    if abs(cross) > 1e-5:
        return False
    return min(x1, x2) - 1e-6 <= p[0] <= max(x1, x2) + 1e-6 and min(y1, y2) - 1e-6 <= p[1] <= max(y1, y2) + 1e-6


def count_triangles(segs) -> int:
    pts = set()
    for s in segs:
        pts.add((round(s[0][0], 6), round(s[0][1], 6)))
        pts.add((round(s[1][0], 6), round(s[1][1], 6)))
    for a, b in itertools.combinations(segs, 2):
        p = _intersect(a, b)
        if p:
            pts.add(p)
    pts = sorted(pts)
    on = {p: frozenset(i for i, s in enumerate(segs) if _on_segment(p, s)) for p in pts}

    def joined(p, q):
        return bool(on[p] & on[q])

    count = 0
    for a, b, c in itertools.combinations(pts, 3):
        area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(area) < 1e-6:
            continue
        if joined(a, b) and joined(b, c) and joined(a, c):
            count += 1
    return count


def _triangle_cevians(rng, difficulty):
    apex, bl, br = (0.5, 0.0), (0.0, 1.0), (1.0, 1.0)
    segs = [(apex, bl), (apex, br), (bl, br)]
    k = {"easy": 2, "medium": 3, "hard": 3}[difficulty]
    xs = sorted(rng.sample([0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8], k))
    segs += [(apex, (x, 1.0)) for x in xs]
    h = {"easy": 0, "medium": 1, "hard": 2}[difficulty]
    for y in sorted(rng.sample([0.35, 0.5, 0.65, 0.8], h)):
        segs.append(((0.5 - 0.5 * y, y), (0.5 + 0.5 * y, y)))
    return segs


def _square_diagonals(rng, difficulty):
    a, b, c, d = (0, 0), (1, 0), (1, 1), (0, 1)
    segs = [(a, b), (b, c), (c, d), (d, a), (a, c), (b, d)]
    if difficulty != "easy":
        segs += [((0.5, 0), (0.5, 1))] if rng.random() < 0.5 else [((0, 0.5), (1, 0.5))]
    if difficulty == "hard":
        segs += [((0.5, 0), (1, 0.5)), ((1, 0.5), (0.5, 1)), ((0.5, 1), (0, 0.5)), ((0, 0.5), (0.5, 0))]
    return segs


def _rectangle_strips(rng, difficulty):
    w = 1.6
    segs = [((0, 0), (w, 0)), ((w, 0), (w, 1)), ((w, 1), (0, 1)), ((0, 1), (0, 0))]
    n = {"easy": 1, "medium": 2, "hard": 3}[difficulty]
    for i in range(1, n + 1):
        x = w * i / (n + 1)
        segs.append(((x, 0), (x, 1)))
    segs += [((0, 0), (w, 1)), ((0, 1), (w, 0))]
    return segs


def generate(rng: random.Random, difficulty: str = "easy") -> FigureItem:
    builder = rng.choice([_triangle_cevians, _square_diagonals, _rectangle_strips])
    segs = builder(rng, difficulty)
    n = count_triangles(segs)
    xs = [p[0] for s in segs for p in s]
    ys = [p[1] for s in segs for p in s]
    scale = 150 / max(max(xs) - min(xs), max(ys) - min(ys))
    pad = 10
    body = "".join(
        line(pad + (s[0][0] - min(xs)) * scale, pad + (s[0][1] - min(ys)) * scale,
             pad + (s[1][0] - min(xs)) * scale, pad + (s[1][1] - min(ys)) * scale)
        for s in segs
    )
    fig = svg((max(xs) - min(xs)) * scale + 2 * pad, (max(ys) - min(ys)) * scale + 2 * pad, body)
    offsets = rng.sample([-4, -3, -2, -1, 1, 2, 3, 4, 6], 6)
    distract = []
    for o in offsets:
        v = n + o
        if v > 0 and v not in distract:
            distract.append(v)
        if len(distract) == 3:
            break
    choices, ans = place(rng, n, distract)
    return FigureItem(
        topic="Counting figures",
        qtype="counting_figures",
        stem="Find the number of triangles in the given figure.",
        figure_svg=fig,
        options=[str(c) for c in choices],
        answer=ans,
        solution=(
            f"Label every intersection point and count the triangles systematically: single-region triangles first, "
            f"then triangles made of two, three and more regions. The total number of triangles is {n}."
        ),
    )

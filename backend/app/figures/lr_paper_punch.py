"""Paper folding and punching: fold a square sheet once or twice, punch holes, ask for the unfolded sheet."""
from __future__ import annotations

import random

from .base import FIG_OPTION_LABELS, FigureItem, place
from .svg import circle, labelled_row, line, polygon, rect, svg

N = 4  # sheet is an N x N grid of cells
CELL = 18
PAD = 8

# Each fold maps the half that is folded over onto the half that stays.
FOLDS = {
    # name: (description, keep(r,c) -> bool, mirror(r,c) -> (r,c))
    "v": ("right half folded onto the left half", lambda r, c: c < N // 2, lambda r, c: (r, N - 1 - c)),
    "h": ("top half folded onto the bottom half", lambda r, c: r >= N // 2, lambda r, c: (N - 1 - r, c)),
    "d": ("upper-right triangle folded onto the lower-left triangle along the diagonal", lambda r, c: r > c, lambda r, c: (c, r)),
}


def _sheet(holes: set[tuple[int, int]], cells=None, size=N) -> str:
    w = size * CELL + 2 * PAD
    body = [rect(PAD, PAD, size * CELL, size * CELL)]
    for r, c in sorted(holes):
        body.append(circle(PAD + (c + 0.5) * CELL, PAD + (r + 0.5) * CELL, CELL * 0.26, filled=True))
    return svg(w, w, "".join(body))


def _folded_panel(folds: list[str], holes: set | None = None, show_next: str | None = None) -> str:
    """Draw the sheet after the given folds (outline of the remaining region), optional holes and next fold line."""
    w = N * CELL + 2 * PAD
    x0, y0, s = PAD, PAD, N * CELL
    # Region after folds, as polygon in sheet coordinates.
    region = [(0, 0), (s, 0), (s, s), (0, s)]
    for f in folds:
        if f == "v":
            region = _clip(region, lambda p: p[0] <= s / 2 + 1e-6)
        elif f == "h":
            region = _clip(region, lambda p: p[1] >= s / 2 - 1e-6)
        else:
            region = _clip(region, lambda p: p[1] >= p[0] - 1e-6)
    body = [rect(x0, y0, s, s, 'stroke-dasharray="3 3" stroke="#999"')]
    body.append(polygon([(x0 + x, y0 + y) for x, y in region]))
    if show_next == "v":
        body.append(line(x0 + s / 2, y0 - 4, x0 + s / 2, y0 + s + 4, 'stroke-dasharray="5 3"'))
    elif show_next == "h":
        body.append(line(x0 - 4, y0 + s / 2, x0 + s + 4, y0 + s / 2, 'stroke-dasharray="5 3"'))
    elif show_next == "d":
        body.append(line(x0 - 3, y0 - 3, x0 + s + 3, y0 + s + 3, 'stroke-dasharray="5 3"'))
    for r, c in sorted(holes or ()):
        body.append(circle(x0 + (c + 0.5) * CELL, y0 + (r + 0.5) * CELL, CELL * 0.26, filled=True))
    return svg(w, w, "".join(body))


def _clip(poly, inside):
    """Clip polygon against a half-plane given by an inside() predicate (Sutherland-Hodgman, bisection for the edge point)."""
    out = []
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        ia, ib = inside(a), inside(b)
        if ia:
            out.append(a)
        if ia != ib:
            lo, hi = (a, b) if ia else (b, a)
            for _ in range(40):
                mid = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2)
                if inside(mid):
                    lo = mid
                else:
                    hi = mid
            out.append(lo)
    return out


def _unfold(holes: set, folds: list[str]) -> set:
    cur = set(holes)
    for f in reversed(folds):
        mirror = FOLDS[f][2]
        cur |= {mirror(r, c) for r, c in cur}
    return cur


def generate(rng: random.Random, difficulty: str = "easy") -> FigureItem:
    for _ in range(200):
        nfolds = 1 if difficulty == "easy" else 2 if difficulty == "hard" else rng.choice([1, 2])
        if nfolds == 1:
            folds = [rng.choice(["v", "h", "d"])]
        else:
            folds = rng.choice([["v", "h"], ["h", "v"]])
        allowed = [
            (r, c) for r in range(N) for c in range(N)
            if all(FOLDS[f][1](r, c) for f in folds) and r != c
        ]
        k = rng.randint(1, 2) if difficulty == "easy" else rng.randint(2, 3)
        if len(allowed) < k:
            continue
        punched = set(rng.sample(allowed, k))
        correct = _unfold(punched, folds)

        # Distractors: no unfolding, unfolding along a wrong axis, one hole missing / one extra.
        wrong_axis = [f2 for f2 in "vhd" if f2 not in folds]
        cands = [
            punched,
            _unfold(punched, [rng.choice(wrong_axis)]) | punched,
            correct - {rng.choice(sorted(correct))},
        ]
        if nfolds == 2:
            cands.append(_unfold(punched, folds[1:]))
        free = [(r, c) for r in range(N) for c in range(N) if (r, c) not in correct]
        cands.append(correct | {rng.choice(free)})
        uniq = []
        for cset in cands:
            if cset != correct and cset and cset not in uniq:
                uniq.append(cset)
        if len(uniq) < 3:
            continue
        distractors = rng.sample(uniq, 3)
        choices, ans = place(rng, correct, distractors)

        panels = []
        done: list[str] = []
        for f in folds:
            panels.append(_folded_panel(done, show_next=f))
            done.append(f)
        panels.append(_folded_panel(done, holes=punched))
        w = N * CELL + 2 * PAD
        fig = labelled_row(panels, w, w, [f"Fig. {i + 1}" for i in range(len(panels))])
        opts = [_sheet(cset) for cset in choices]
        steps = "; then ".join(FOLDS[f][0] for f in folds)
        solution = (
            f"The sheet is folded ({steps}) and punched. On unfolding, every hole is reflected "
            f"about each fold line in reverse order, giving {len(correct)} holes placed symmetrically about the fold "
            f"line(s). Only option ({'ABCD'[ans]}) shows this arrangement."
        )
        return FigureItem(
            topic="Paper folding and punching",
            qtype="paper_punch",
            stem=(
                "A square sheet of paper is folded along the dotted line(s) and then punched as shown in the "
                "question figures. How will the paper look when unfolded?"
            ),
            figure_svg=fig,
            options=list(FIG_OPTION_LABELS),
            option_svgs=opts,
            answer=ans,
            solution=solution,
        )
    raise RuntimeError("paper_punch: could not build distinct options")

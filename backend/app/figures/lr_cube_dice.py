"""Cube and dice: (a) several views of one die -> face opposite X, (b) cube net -> face opposite X.

Both variants are solved by simulating the cube, so the key is correct by construction.
"""
from __future__ import annotations

import random

from .base import FigureItem, place
from .svg import labelled_row, polygon, rect, svg, text

# Cube body slots 0..5; opposite pairs are (0,1), (2,3), (4,5).
OPP = {0: 1, 1: 0, 2: 3, 3: 2, 4: 5, 5: 4}
START = {"U": 0, "D": 1, "N": 2, "S": 3, "E": 4, "W": 5}


def roll(state: dict, d: str) -> dict:
    s = dict(state)
    if d == "E":
        s["D"], s["E"], s["U"], s["W"] = state["E"], state["U"], state["W"], state["D"]
    elif d == "W":
        s["D"], s["W"], s["U"], s["E"] = state["W"], state["U"], state["E"], state["D"]
    elif d == "N":
        s["D"], s["N"], s["U"], s["S"] = state["N"], state["U"], state["S"], state["D"]
    elif d == "S":
        s["D"], s["S"], s["U"], s["N"] = state["S"], state["U"], state["N"], state["D"]
    elif d == "T":  # turn about the vertical axis
        s["N"], s["E"], s["S"], s["W"] = state["W"], state["N"], state["E"], state["S"]
    return s


def all_orientations() -> list[dict]:
    seen, out, frontier = set(), [], [START]
    while frontier:
        st = frontier.pop()
        key = tuple(st[k] for k in "UDNSEW")
        if key in seen:
            continue
        seen.add(key)
        out.append(st)
        frontier += [roll(st, "E"), roll(st, "N"), roll(st, "T")]
    return out


ORIENTS = all_orientations()  # 24


def _iso_cube(top: str, front: str, right: str, size: float = 40) -> str:
    """Isometric cube showing top / front / right faces with labels."""
    s = size
    dx, dy = s * 0.5, s * 0.32
    x0, y0 = 8, 8 + dy
    front_pts = [(x0, y0), (x0 + s, y0), (x0 + s, y0 + s), (x0, y0 + s)]
    top_pts = [(x0, y0), (x0 + dx, y0 - dy), (x0 + s + dx, y0 - dy), (x0 + s, y0)]
    right_pts = [(x0 + s, y0), (x0 + s + dx, y0 - dy), (x0 + s + dx, y0 + s - dy), (x0 + s, y0 + s)]
    body = [polygon(front_pts), polygon(top_pts), polygon(right_pts)]
    body.append(text(x0 + s / 2, y0 + s / 2, front, size=16))
    body.append(text(x0 + s / 2 + dx / 2, y0 - dy / 2, top, size=11))
    body.append(text(x0 + s + dx / 2, y0 + s / 2 - dy / 2, right, size=12))
    w, h = x0 + s + dx + 8, y0 + s + 8
    return svg(w, h, "".join(body)), w, h


def _views_variant(rng: random.Random, difficulty: str, labels: list[str]) -> FigureItem:
    slot_label = dict(zip(range(6), labels))
    for _ in range(500):
        nviews = 3 if difficulty != "easy" else rng.choice([2, 3])
        views = rng.sample(ORIENTS, nviews)
        target_slot = rng.randrange(6)
        seen_with = set()
        appears = set()
        for v in views:
            faces = {v["U"], v["S"], v["E"]}  # top, front (south), right (east)
            appears |= faces
            if target_slot in faces:
                seen_with |= faces - {target_slot}
        opp = OPP[target_slot]
        adj = set(range(6)) - {target_slot, opp}
        if seen_with != adj:
            continue
        if opp not in appears and difficulty != "easy":
            continue
        # Easy: each view must show the target; hard: allow views that do not.
        tgt_views = sum(target_slot in {v["U"], v["S"], v["E"]} for v in views)
        if difficulty == "easy" and tgt_views < 2:
            continue
        cubes = [_iso_cube(slot_label[v["U"]], slot_label[v["S"]], slot_label[v["E"]]) for v in views]
        w, h = cubes[0][1], cubes[0][2]
        fig = labelled_row([c[0] for c in cubes], w, h, [f"({i + 1})" for i in range(nviews)], gap=22)
        distract = rng.sample(sorted(adj), 3)
        choices, ans = place(rng, opp, distract)
        tl = slot_label[target_slot]
        others = ", ".join(slot_label[s] for s in sorted(adj))
        return FigureItem(
            topic="Cube and dice",
            qtype="dice_views",
            stem=f"Different positions of the same dice are shown below. Which symbol will be on the face opposite to the face showing **{tl}**?",
            figure_svg=fig,
            options=[slot_label[c] for c in choices],
            answer=ans,
            solution=(
                f"In the given positions, the faces adjacent to {tl} are {others}. "
                f"A face can never appear together with its opposite face, so the only remaining face, "
                f"{slot_label[opp]}, is opposite to {tl}."
            ),
        )
    raise RuntimeError("cube_dice: no deducible view set")


NETS = [
    [(0, 1), (1, 0), (1, 1), (1, 2), (1, 3), (2, 1)],
    [(0, 0), (0, 1), (0, 2), (1, 1), (2, 1), (3, 1)],
    [(0, 0), (1, 0), (1, 1), (1, 2), (2, 2), (2, 3)],
    [(0, 1), (1, 1), (1, 0), (2, 1), (2, 2), (3, 2)],
    [(0, 0), (0, 1), (1, 1), (1, 2), (2, 2), (2, 3)],
    [(0, 2), (1, 0), (1, 1), (1, 2), (1, 3), (2, 0)],
    [(0, 0), (1, 0), (1, 1), (1, 2), (1, 3), (2, 3)],
]


def net_opposites(cells: list[tuple[int, int]]) -> dict:
    """Fold a net by rolling a cube across it; return cell -> opposite cell."""
    cellset = set(cells)
    bottom = {cells[0]: START["D"]}
    states = {cells[0]: START}
    stack = [cells[0]]
    moves = {(0, 1): "E", (0, -1): "W", (-1, 0): "N", (1, 0): "S"}
    while stack:
        r, c = stack.pop()
        for (dr, dc), d in moves.items():
            nb = (r + dr, c + dc)
            if nb in cellset and nb not in states:
                st = roll(states[(r, c)], d)
                states[nb] = st
                bottom[nb] = st["D"]
                stack.append(nb)
    slot_cell = {v: k for k, v in bottom.items()}
    assert len(slot_cell) == 6, "invalid net"
    return {cell: slot_cell[OPP[slot]] for cell, slot in bottom.items()}


def _net_variant(rng: random.Random, labels: list[str]) -> FigureItem:
    cells = rng.choice(NETS)
    if rng.random() < 0.5:  # mirror the net horizontally for variety
        mc = max(c for _, c in cells)
        cells = [(r, mc - c) for r, c in cells]
    opp = net_opposites(cells)
    lab = dict(zip(cells, rng.sample(labels, 6)))
    target = rng.choice(cells)
    correct = lab[opp[target]]
    others = [lab[c] for c in cells if c not in (target, opp[target])]
    choices, ans = place(rng, correct, rng.sample(others, 3))
    cs = 34
    rows = max(r for r, _ in cells) + 1
    cols = max(c for _, c in cells) + 1
    body = []
    for (r, c), l in lab.items():
        body.append(rect(6 + c * cs, 6 + r * cs, cs, cs))
        body.append(text(6 + c * cs + cs / 2, 6 + r * cs + cs / 2, l, size=15))
    fig = svg(cols * cs + 12, rows * cs + 12, "".join(body))
    pairs = []
    done = set()
    for c in cells:
        if c not in done:
            pairs.append(f"{lab[c]}–{lab[opp[c]]}")
            done |= {c, opp[c]}
    return FigureItem(
        topic="Cube and dice",
        qtype="cube_net",
        stem=f"When the sheet shown below is folded to form a cube, which symbol will lie on the face opposite to **{lab[target]}**?",
        figure_svg=fig,
        options=choices,
        answer=ans,
        solution=(
            "On folding, faces separated by exactly one face in a straight line become opposite. "
            f"The opposite pairs are {', '.join(pairs)}. Hence {correct} is opposite to {lab[target]}."
        ),
    )


LABEL_SETS = [
    ["1", "2", "3", "4", "5", "6"],
    ["A", "B", "C", "D", "E", "F"],
    ["P", "Q", "R", "S", "T", "U"],
    ["★", "●", "▲", "■", "◆", "✚"],
    ["2", "4", "6", "8", "10", "12"],
]


def generate(rng: random.Random, difficulty: str = "easy") -> FigureItem:
    labels = rng.choice(LABEL_SETS)
    labels = rng.sample(labels, 6)
    if rng.random() < 0.55:
        return _views_variant(rng, difficulty, labels)
    return _net_variant(rng, labels)

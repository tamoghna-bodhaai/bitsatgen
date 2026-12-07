from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass
class FigureItem:
    """A fully specified figure question produced deterministically from a seed."""

    topic: str
    qtype: str
    stem: str
    options: list[str]
    answer: int
    solution: str
    figure_svg: str | None = None
    option_svgs: list[str] | None = None
    subtopic: str | None = None  # rule/form actually used, for rotation across papers


def place(rng: random.Random, correct, distractors: list) -> tuple[list, int]:
    """Shuffle the correct choice among three distractors; return (choices, index_of_correct)."""
    assert len(distractors) == 3
    choices = [correct, *distractors]
    order = list(range(4))
    rng.shuffle(order)
    return [choices[i] for i in order], order.index(0)


FIG_OPTION_LABELS = ["", "", "", ""]  # options are pictures; text is empty and the letter is printed by the renderer

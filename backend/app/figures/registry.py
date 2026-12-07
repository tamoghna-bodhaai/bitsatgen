from __future__ import annotations

import random
import re
from typing import Callable

from . import lr_counting, lr_cube_dice, lr_mirror, lr_paper_punch, lr_shapes
from .lr_text import TEXT_GENERATORS
from .base import FigureItem

GENERATORS: dict[str, Callable[[random.Random, str], FigureItem]] = {
    "paper_punch": lr_paper_punch.generate,
    "cube_dice": lr_cube_dice.generate,
    "mirror_image": lr_mirror.generate,
    "figure_series": lr_shapes.figure_series,
    "odd_figure": lr_shapes.odd_figure,
    "pattern_completion": lr_shapes.pattern_completion,
    "counting_figures": lr_counting.generate,
    **TEXT_GENERATORS,
}
PICTURE_GENERATORS = {"paper_punch", "cube_dice", "mirror_image", "figure_series", "odd_figure", "pattern_completion",
                      "counting_figures"}


# Instruction lines as the 2025/2026 papers word them, so the picture items do not read identically every paper.
# Keyed by the generator's fixed stem; {t} is the dice/cube target symbol.
_WORDINGS: dict[str, list[str]] = {
    "Find the number of triangles in the given figure.": [
        "Find the number of triangles in the given figure.",
        "How many triangles are there in the figure given below?",
        "Count the number of triangles in the following figure.",
    ],
    "Select the figure from the options that will continue the series given in the problem figures.": [
        "Select the figure from the options that will continue the series given in the problem figures.",
        "Select the figure that will replace the question mark (?) in the following figure series.",
        "Which answer figure will continue the series established by the problem figures?",
    ],
    "Of the four figures given below, three are alike in some manner and one is different. Select the figure that is "
    "different.": [
        "Of the four figures given below, three are alike in some manner and one is different. Select the figure that "
        "is different.",
        "Four figures (a), (b), (c), (d) are given; three of them are similar in some way and one is different. "
        "Select the figure which is different.",
        "Choose the odd figure out from the given alternatives.",
    ],
    "Select the option that will complete the pattern in the problem figure.": [
        "Select the option that will complete the pattern in the problem figure.",
        "Identify the answer figure that completes the pattern in the question figure.",
        "Which of the answer figures will fill the blank part of the problem figure so that the pattern is complete?",
    ],
    "A square sheet of paper is folded along the dotted line(s) and then punched as shown in the question figures. "
    "How will the paper look when unfolded?": [
        "A square sheet of paper is folded along the dotted line(s) and then punched as shown in the question figures. "
        "How will the paper look when unfolded?",
        "A piece of paper is folded and punched as shown below in the question figures. From the given answer "
        "figures, indicate how it will appear when opened.",
        "The question figures show how a square sheet is folded and where it is punched. Which answer figure shows "
        "the sheet when it is completely unfolded?",
    ],
    "Different positions of the same dice are shown below. Which symbol will be on the face opposite to the face "
    "showing **{t}**?": [
        "Different positions of the same dice are shown below. Which symbol will be on the face opposite to the face "
        "showing **{t}**?",
        "Views of a single dice are shown below. Which symbol lies opposite **{t}**?",
        "Three positions of the same dice are shown. Find the symbol on the face opposite to **{t}**.",
    ],
    "When the sheet shown below is folded to form a cube, which symbol will lie on the face opposite to **{t}**?": [
        "When the sheet shown below is folded to form a cube, which symbol will lie on the face opposite to **{t}**?",
        "The figure below is folded to form a cube. Which symbol will be opposite the face bearing **{t}**?",
        "If the given sheet is folded into a cube, which face will be opposite to **{t}**?",
    ],
}


def _reword(stem: str, rng: random.Random) -> str:
    target = re.search(r"\*\*(.+?)\*\*", stem)
    key = stem.replace(f"**{target.group(1)}**", "**{t}**") if target else stem
    options = _WORDINGS.get(key)
    if not options:
        return stem
    out = rng.choice(options)
    return out.replace("{t}", target.group(1)) if target else out


def generate(name: str, seed: int, difficulty: str) -> FigureItem:
    item = GENERATORS[name](random.Random(seed), difficulty)
    item.stem = _reword(item.stem, random.Random(seed ^ 0x5EED))
    return item

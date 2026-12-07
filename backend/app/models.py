from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

import re

from pydantic import BaseModel, Field, field_validator

Section = Literal["physics", "chemistry", "english", "reasoning", "mathematics"]
Difficulty = Literal["easy", "medium", "hard"]
Level = Literal["reference", "harder", "hardest"]

SECTION_TITLES = {
    "physics": "Physics",
    "chemistry": "Chemistry",
    "english": "English Proficiency",
    "reasoning": "Logical Reasoning",
    "mathematics": "Mathematics",
}
LETTERS = "ABCD"
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # stray control bytes from model replies break KaTeX/pandoc


class SlotSpec(BaseModel):
    """What the planner asks a writer (or figure generator) to produce for one question number."""

    number: int
    section: Section
    topic: str
    subtopic: str | None = None
    qtype: str
    difficulty: Difficulty
    generator: str | None = None  # deterministic LR generator (picture items and rule-based text items)
    group: str | None = None  # slots sharing a passage share a group id
    bonus: bool = False
    # Hard PCM slot on a harder/hardest paper: a second topic/sub-topic the solution must also use (multi-concept item).
    link: str | None = None


class FigureSpec(BaseModel):
    """The writer's drawing brief for a stem figure; the figure engine turns it into `Question.figure_svg`."""

    kind: Literal["circuit", "diagram", "plot", "chem"]
    description: str
    smiles: str | None = None  # kind=chem only ("A.B" structure set, "A>>B" / "A>reagent>B" reaction scheme)


class Question(BaseModel):
    number: int
    section: Section
    topic: str
    subtopic: str | None = None
    qtype: str
    difficulty: Difficulty
    bonus: bool = False
    passage: str | None = None  # shared passage (reading comprehension); shown once per group
    group: str | None = None
    stem: str  # Markdown + $LaTeX$; may contain [[smiles:...]] placeholders
    options: list[str] = Field(min_length=4, max_length=4)
    option_svgs: list[str] | None = None  # figure options (LR figure items, chemical structures)
    figure_svg: str | None = None  # figure attached to the stem
    figure_spec: FigureSpec | None = None  # writer's brief the stem figure is drawn from (LLM questions)
    answer: int = Field(ge=0, le=3)
    solution: str = ""
    source: Literal["llm", "generator"] = "llm"
    verified: bool | None = None  # None = not checked (generator items are correct by construction)
    verifier_note: str | None = None
    attempts: int = 1
    anchor: str | None = None  # id of the real BITSAT question whose form and voice the writer followed

    @field_validator("stem", "solution", "passage", "options", mode="before")
    @classmethod
    def _drop_control_chars(cls, v):
        if isinstance(v, str):
            return _CONTROL.sub("", v)
        if isinstance(v, list):
            return [_CONTROL.sub("", o) if isinstance(o, str) else o for o in v]
        return v

    @property
    def answer_letter(self) -> str:
        return LETTERS[self.answer]


class GenerationRequest(BaseModel):
    level: Level = "reference"
    title: str | None = None  # e.g. "BITSAT Practice Paper 2027 – Set 1"
    show_section_headers: bool = False
    seed: int | None = None


class Paper(BaseModel):
    id: str
    title: str
    level: Level
    seed: int
    show_section_headers: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    questions: list[Question]
    cost_usd: float = 0.0
    stats: dict = Field(default_factory=dict)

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


# ------------------------------------------------------------------ institute branding
SlotContent = Literal["none", "logo", "institute", "logo_institute", "tagline", "institute_tagline",
                      "logo_institute_tagline", "paper_title", "variant", "custom", "page", "date"]
Masthead = Literal["none", "logo_left", "logo_center", "logo_right", "text_only"]
_LOGO = re.compile(r"^data:image/(png|jpeg|webp|svg\+xml);base64,[A-Za-z0-9+/=\s]+$")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_LOGO_CHARS = 2_000_000  # ~1.5 MB image as base64


class Band(BaseModel):
    """A running header or footer: the three standard alignment positions."""

    left: SlotContent = "none"
    center: SlotContent = "none"
    right: SlotContent = "none"
    custom_text: str = Field("", max_length=120)  # printed by any slot set to "custom"
    rule: bool = True  # hairline between the band and the body

    def slots(self) -> list[SlotContent]:
        return [self.left, self.center, self.right]

    @property
    def empty(self) -> bool:
        return all(s == "none" for s in self.slots())


class Watermark(BaseModel):
    kind: Literal["none", "text", "logo"] = "none"
    text: str = Field("", max_length=60)
    placement: Literal["diagonal", "horizontal", "tiled"] = "diagonal"
    opacity: float = Field(0.08, ge=0.02, le=0.3)
    size: Literal["small", "medium", "large"] = "medium"


class Brand(BaseModel):
    """An institute's branding: first-page masthead, running header/footer, watermark."""

    id: str = ""
    name: str = Field(min_length=1, max_length=80)  # label shown in pickers
    institute: str = Field("", max_length=120)
    tagline: str = Field("", max_length=160)  # address, "Mock Test Series 2027", ...
    logo: str | None = None  # data URL
    template: str = "classic_center"
    masthead: Masthead = "logo_center"
    header: Band = Field(default_factory=Band)
    footer: Band = Field(default_factory=Band)
    watermark: Watermark = Field(default_factory=Watermark)
    accent: str = "#111111"
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @field_validator("logo")
    @classmethod
    def _check_logo(cls, v):
        if v in (None, ""):
            return None
        if len(v) > MAX_LOGO_CHARS:
            raise ValueError("logo is larger than 1.5 MB")
        if not _LOGO.match(v):
            raise ValueError("logo must be a PNG, JPEG, WebP or SVG image")
        return v

    @field_validator("accent")
    @classmethod
    def _check_accent(cls, v):
        if not _HEX.match(v):
            raise ValueError("accent must be a colour like #1f2937")
        return v.lower()


class GenerationRequest(BaseModel):
    level: Level = "reference"
    title: str | None = None  # e.g. "BITSAT Practice Paper 2027 – Set 1"
    show_section_headers: bool = False
    seed: int | None = None
    brand_id: str | None = None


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
    brand: Brand | None = None  # snapshot: editing or deleting the saved brand doesn't change this paper

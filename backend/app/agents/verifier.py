"""Solver agent: blind-solves a question (no key) with a different model family than the writer."""
from __future__ import annotations

from dataclasses import dataclass

from .. import config
from ..llm.openrouter import LLMError, OpenRouterClient
from ..models import Question
from .prompts import ARBITER_SYSTEM, VERIFIER_SYSTEM, arbiter_user, verifier_user


ISSUES = ("out_of_syllabus", "ambiguous", "messy_numbers", "not_bitsat_style")
SOLVE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "enum": ["A", "B", "C", "D", "X"]},
        "confidence": {"type": "number"},
        "working": {"type": "string"},
        "difficulty": {"type": "string", "enum": ["easy", "medium", "hard"]},
        "issues": {"type": "array", "items": {"type": "string", "enum": list(ISSUES)}},
    },
    "required": ["answer", "confidence", "working", "difficulty", "issues"],
    "additionalProperties": False,
}
ARBITER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "enum": ["A", "B", "C", "D", "X"]},
        "solution": {"type": "string"},
    },
    "required": ["answer", "solution"],
    "additionalProperties": False,
}


def figure_description(q: Question) -> str | None:
    """What the solver is told about the stem figure (it never sees the drawing)."""
    if q.figure_spec:
        return q.figure_spec.description + (f" (structure drawn from SMILES {q.figure_spec.smiles})"
                                            if q.figure_spec.smiles else "")
    if q.verifier_note and q.verifier_note.startswith("figure: "):
        return q.verifier_note[len("figure: "):]
    return None


@dataclass
class Verdict:
    agrees: bool
    answer: str  # A-D or X, or "?" when the solver failed
    confidence: float
    working: str
    difficulty: str | None = None  # the examiner's rating: easy / medium / hard
    issues: tuple[str, ...] = ()


class SolverAgent:
    name = "verifier"

    def __init__(self, client: OpenRouterClient):
        self.client = client

    async def solve(self, q: Question, effort: str | None = None, model: str | None = None) -> Verdict:
        payload = {"stem": q.stem, "options": q.options, "passage": q.passage}
        if figure_description(q):
            payload["figure_description"] = figure_description(q)
        try:
            data = await self.client.chat_json(
                agent=self.name if model is None else "verifier2", model=model or config.VERIFIER_MODEL,
                system=VERIFIER_SYSTEM, user=verifier_user(payload),
                max_tokens=5000, temperature=0.2, reasoning_effort=effort or config.VERIFIER_REASONING_EFFORT,
                schema=SOLVE_SCHEMA, required=("answer",),
            )
        except LLMError as e:
            return Verdict(agrees=False, answer="?", confidence=0.0, working=f"solver error: {e}")
        ans = str(data.get("answer", "?")).strip().upper()[:1] or "?"
        try:
            conf = float(data.get("confidence", 0))
        except (TypeError, ValueError):
            conf = 0.0
        diff = str(data.get("difficulty") or "").strip().lower()
        raw = data.get("issues") if isinstance(data.get("issues"), list) else []
        return Verdict(agrees=(ans == q.answer_letter), answer=ans, confidence=conf,
                       working=str(data.get("working", ""))[:400],
                       difficulty=diff if diff in ("easy", "medium", "hard") else None,
                       issues=tuple(i for i in raw if i in ISSUES))


    async def arbitrate(self, q: Question, solver_answer: str, solver_working: str) -> tuple[str, str]:
        """Final dispute resolution at high reasoning effort. Returns (answer letter or X, solution)."""
        payload = {"stem": q.stem, "options": q.options, "passage": q.passage, "solution": q.solution}
        if figure_description(q):
            payload["figure_description"] = figure_description(q)
        try:
            data = await self.client.chat_json(
                agent="arbiter", model=config.VERIFIER_MODEL, system=ARBITER_SYSTEM,
                user=arbiter_user(payload, q.answer_letter, solver_answer, solver_working),
                max_tokens=8000, temperature=0.1, reasoning_effort="high",
                schema=ARBITER_SCHEMA, required=("answer",),
            )
        except LLMError:
            return "X", ""
        ans = str(data.get("answer", "X")).strip().upper()[:1]
        return (ans if ans in "ABCDX" else "X"), str(data.get("solution", "")).strip()

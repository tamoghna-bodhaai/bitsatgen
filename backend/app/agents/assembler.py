"""Assembler agent: final ordering and answer-letter balancing."""
from __future__ import annotations

import random
import re
from collections import Counter

from ..models import Question

# Options that reference other options (or positions) must keep their order.
_POSITIONAL = re.compile(
    r"\b(both|all of|none of|neither|either|above|below|no improvement|no error)\b|\([A-D]\)|\b[A-D]\s+and\s+[A-D]\b"
    r"|^\s*[A-D]\s*$",
    re.I,
)
# Letter references inside a solution ("option (B)", "Figure (D)", "option $C$"); remapped after a shuffle.
_LETTER_REF = re.compile(r"(\b(?:options?|figures?|choices?)\s*\(?\$?)([A-D])(?![A-Za-z])", re.I)


def remap_letters(text: str, old_to_new: dict[int, int]) -> str:
    """Rewrite option-letter references in `text` after the options were permuted (old index -> new index)."""
    if not text:
        return text
    return _LETTER_REF.sub(lambda m: m.group(1) + "ABCD"[old_to_new["ABCD".index(m.group(2).upper())]], text)


def shufflable(q: Question) -> bool:
    if q.qtype in ("error_spotting", "syllogism", "coded_inequality"):  # options are positional parts / fixed standard set
        return False
    return not any(_POSITIONAL.search(o) for o in q.options)


def _permute(q: Question, new_answer: int, rng: random.Random) -> None:
    order = [i for i in range(4) if i != q.answer]
    rng.shuffle(order)
    order.insert(new_answer, q.answer)  # order[new_pos] = old_index
    q.options = [q.options[i] for i in order]
    if q.option_svgs:
        q.option_svgs = [q.option_svgs[i] for i in order]
    q.answer = new_answer
    q.solution = remap_letters(q.solution, {old: new for new, old in enumerate(order)})


def balance_answers(questions: list[Question], rng: random.Random) -> Counter:
    """Shuffle option order so the key is spread roughly evenly over A-D (generators already randomise)."""
    movable = [q for q in questions if shufflable(q)]
    fixed = Counter(q.answer for q in questions if not shufflable(q))
    n = len(questions)
    target = [n // 4 + (1 if i < n % 4 else 0) for i in range(4)]
    need = [max(0, target[i] - fixed[i]) for i in range(4)]
    slots = [i for i in range(4) for _ in range(need[i])]
    while len(slots) < len(movable):
        slots.append(rng.randrange(4))
    rng.shuffle(slots)
    for q, a in zip(movable, slots):
        _permute(q, a, rng)
    return Counter("ABCD"[q.answer] for q in questions)


def assemble(questions: dict[int, Question], rng: random.Random) -> tuple[list[Question], dict]:
    ordered = [questions[n] for n in sorted(questions)]
    dist = balance_answers(ordered, rng)
    return ordered, {"answer_distribution": dict(sorted(dist.items()))}

"""Critic agent: rule-based QA on every written question (format, key sanity, structures, uniqueness)."""
from __future__ import annotations

import re

from ..figures.chem_rdkit import invalid_placeholders
from ..models import Question
from ..store import Store

_WS = re.compile(r"\s+")


def _norm(s: str) -> str:
    return _WS.sub("", s.lower()).replace("\\,", "").replace("\\", "")


def _strip_math(s: str) -> str:
    return re.sub(r"\$\$.*?\$\$|\$[^$]*\$", " ", s, flags=re.S)


_UNIT = re.compile(r"\\(?:text|mathrm)\s*\{([^{}]*)\}")
_FRAC = re.compile(r"\\d?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}")
_POW10 = re.compile(r"\\times\s*10\s*\^\s*\{?\s*([+-]?\d+)\s*\}?")
_ARITH = re.compile(r"^[0-9.+\-*/()e]+$")


def numeric_value(opt: str) -> tuple[float, str] | None:
    """(value, unit) for options that are plain numbers, fractions or a x 10^k, else None."""
    s = opt.replace("$", "")
    units = " ".join(u.strip() for u in _UNIT.findall(s))
    s = _UNIT.sub(" ", s)
    s = re.sub(r"\\[,;:! ]|\\q?quad", " ", s)
    s = _POW10.sub(r"*10**(\1)", s)
    s = _FRAC.sub(r"((\1)/(\2))", s)
    s = s.replace("\\left", "").replace("\\right", "").replace("{", "(").replace("}", ")").strip()
    m = re.match(r"[0-9.+\-*/() ]*", s)
    expr, tail = m.group(0).strip(), s[m.end():].strip()
    if tail and not re.match(r"[A-Za-z%°^]", tail):  # anything but a unit after the number: not a plain value
        return None
    expr = expr.replace(" ", "")
    if not expr or not re.search(r"\d", expr) or not _ARITH.match(expr):
        return None
    try:
        val = float(eval(expr, {"__builtins__": {}}, {}))  # whitelisted characters only
    except Exception:
        return None
    return val, (units + " " + tail).strip()


def _same_value_pair(options: list[str]) -> tuple[int, int] | None:
    vals = [numeric_value(o) for o in options]
    for i in range(4):
        for j in range(i + 1, 4):
            a, b = vals[i], vals[j]
            if a and b and a[1] == b[1] and abs(a[0] - b[0]) <= 1e-9 * max(abs(a[0]), abs(b[0])):
                return i, j
    return None


def _balanced_math(s: str) -> bool:
    # $$ counts as two $, so total count must be even.
    return s.replace("\\$", "").count("$") % 2 == 0



_REAGENT_WORDS = re.compile(
    r"\b(treated|heated|warmed|reacts?|reacted|reaction of|followed by|in (the )?presence of|on (heating|treatment|"
    r"hydrolysis|oxidation|reduction)|dehydrat|hydrogenat|hydrolys|oxidi[sz]|reduc|distill|ozonoly|brominat|nitrat|"
    r"chlorinat|electroly|passed (over|through)|with (conc|dil|aq|alc|excess))", re.I)


class CriticAgent:
    name = "critic"

    def __init__(self, store: Store, paper_key: str):
        self.store = store
        self.paper_key = paper_key

    def review(self, q: Question) -> list[str]:
        """Return a list of problems; empty means accepted."""
        problems = []
        if len(q.stem) < 8 and not q.passage:
            problems.append("stem is empty or too short")
        if any(not o.strip() for o in q.options) and not q.option_svgs:
            problems.append("an option is empty")
        normed = [_norm(o) for o in q.options]
        if len(set(normed)) < 4 and not q.option_svgs:
            problems.append("options are not distinct")
        pair = None if q.option_svgs else _same_value_pair(q.options)
        if pair:
            problems.append(f"options {'ABCD'[pair[0]]} and {'ABCD'[pair[1]]} have the same value; every option must differ")
        problems += self._format_rules(q, normed)
        for field, text in (("stem", q.stem), ("solution", q.solution), ("passage", q.passage or "")):
            if not _balanced_math(text):
                problems.append(f"unbalanced $ in {field}")
        if not all(_balanced_math(o) for o in q.options):
            problems.append("unbalanced $ in options")
        bad = invalid_placeholders(q.stem, q.solution, *q.options)
        if bad:
            problems.append(f"invalid SMILES: {', '.join(bad[:3])}")
        if q.source == "llm" and len(q.solution) < 10 and q.section in ("physics", "chemistry", "mathematics"):
            problems.append("solution missing")
        if re.search(r"\b(option|choice|answer)\s*(is\s*|=\s*|:\s*)?\(?\$?[A-Da-d]\$?\)?(?![a-z])"
                     r"|\bcorresponds? to\s*\(?\$?[A-D]\$?\)?(?![A-Za-z])|\(\s*[A-D]\s*\)\s*is (correct|the answer)",
                     q.solution, re.I):
            problems.append("solution refers to option letters")
        if re.search(r"closest (option|answer|value)|nearest option|approximately matches|none of the (options|given)|"
                     r"not (among|in) the options|no option|as (the )?given (in the )?options?|matches (the|an|one) (given )?option|re-?check|recheck|(?-i:\b(?:a|my|the|this) mistake\b)|wait,", q.solution, re.I):
            problems.append("solution does not land exactly on one option (inconsistent key)")
        if q.source == "llm" and q.section in ("physics", "chemistry", "mathematics") and re.search(
                r"(?<![\$\\])\b[a-zA-Z0-9)]\s*\*\s*[a-zA-Z0-9(]|\^\d|sqrt\(", _strip_math(q.solution + " " + q.stem)):
            problems.append("math written as plain text; use LaTeX ($...$) with \\times, ^{}, \\sqrt{}")
        if q.source == "llm" and q.qtype != "reading_comprehension":
            dup = self.store.is_duplicate(q.stem, exclude_key=f"{self.paper_key}:{q.number}")
            if dup:
                seen = " ".join(self.store.stem_of(dup).split())[:200]
                problems.append(f"too similar to existing question ({dup})"
                                + (f": \"{seen}\" - write a different problem, not new numbers on this one" if seen else ""))
        return problems

    @staticmethod
    def _format_rules(q: Question, normed: list[str]) -> list[str]:
        """Item-type rules the reference papers always satisfy."""
        problems = []
        if q.qtype == "sentence_improvement" and any(n.startswith("noimprovement") for n in normed):
            m = re.search(r"<u>(.*?)</u>", q.stem, re.S)
            if not m:
                problems.append("sentence improvement: underline the part to improve with <u>...</u> in the stem")
            elif any(n == _norm(m.group(1)) for n in normed):
                problems.append("sentence improvement: an option repeats the underlined part (same as 'No improvement')")
            plain = _norm(re.sub(r"</?u>", "", q.stem.splitlines()[-1] if q.stem.strip() else ""))
            if plain and any(n == plain for n in normed):
                problems.append("sentence improvement: an option repeats the original sentence (same as 'No improvement')")
        if q.qtype == "para_jumble" and normed[q.answer] == "pqrs":
            problems.append("para-jumble: the correct order must not be the printed order PQRS; relabel the sentences")
        # A reaction may be given over arrows, as a scheme, or in words ("is treated with ... and then ..."), as in
        # the real papers; only a stem that names no reagent or condition at all is not a reaction question.
        if q.qtype == "reaction_identify" and not (
                re.search(r"\\x?(long)?rightarrow|\\to\b|→|->|\[\[smiles:", q.stem)
                or (q.figure_spec and q.figure_spec.kind == "chem")
                or _REAGENT_WORDS.search(q.stem)):
            problems.append("reaction_identify: give the reaction (reactant and reagents, over arrows or in words) "
                            "and ask for X / the product")
        # The lists are the question: without them it cannot be answered (seen printed in a paper).
        if q.qtype == "match_list" and sum(1 for ln in (q.stem + "\n" + (q.passage or "")).replace("\\n", "\n").splitlines()
                                           if ln.strip().startswith("|")) < 4:
            problems.append("match_list: List-I and List-II are missing; print both lists in full in the stem as one "
                            "markdown table (List-I | List-II, rows A/I to D/IV)")
        return problems


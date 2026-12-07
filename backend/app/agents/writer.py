"""Section writer agents: one per subject, turning slot specs into questions."""
from __future__ import annotations

import json
import random
import re
from functools import lru_cache

from .. import config
from ..figures.svg import sanitize_svg
from ..llm.openrouter import LLMError, OpenRouterClient
from ..models import FigureSpec, Question, SlotSpec
from .prompts import WRITER_SYSTEM, writer_user

_PREFIX = re.compile(r"^\s*\(?[A-Da-d1-4][\).:]\s+")
_FIG_KINDS = ("circuit", "diagram", "plot", "chem")


@lru_cache(maxsize=1)
def exemplars() -> list[dict]:
    if not config.EXEMPLARS_PATH.exists():
        return []
    return [json.loads(line) for line in config.EXEMPLARS_PATH.read_text().splitlines() if line.strip()]


# The old pdftotext extraction dropped the typeset maths ("consists of , , and ."); scripts/reextract_reference.py
# re-transcribed the papers with a vision model. Only complete items are shown to the writer as the standard.
_GARBLED = re.compile(
    r"(?:^|\s)[,.;:](?:\s|$)|\b(?:of|is|are|and|with|=)\s*[,.]|\s{2,}"  # punctuation where a term was
    r"|\b(?:if|then|and|that|where|when|of|the|a|an|by|at|to)\s+(?:is|are|be|has|have|would|will|was|then|and)\b"
    r"|(?:\s\S{1,3}){3,}\s*$",  # stray symbols left at the end ("... about the origin, then: F r τ")
    re.I)


_MATH_SEG = re.compile(r"(?<!\\)(\$\$?)(.+?)(?<!\\)\1", re.S)


def _fix_braces(text: str) -> str:
    """Balance the braces inside each $...$ span: a stray '}' ("$600\\ \\mathrm{K}}$") prints as a red KaTeX error.
    Unmatched closers are dropped and unclosed openers closed at the end of the span; escaped \\{ \\} are left alone."""
    def fix(m: re.Match) -> str:
        out, depth, body = [], 0, m.group(2)
        i = 0
        while i < len(body):
            ch = body[i]
            if ch == "\\" and i + 1 < len(body):
                out.append(body[i:i + 2])
                i += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                if depth == 0:
                    i += 1
                    continue
                depth -= 1
            out.append(ch)
            i += 1
        return m.group(1) + "".join(out) + "}" * depth + m.group(1)
    return _MATH_SEG.sub(fix, text)


def _intact(e: dict) -> bool:
    opts = e.get("options") or []
    if e.get("extraction") == "vision":  # maths kept as LaTeX: usable unless cut off or dependent on a picture
        # A figure item is usable once its figure has been described in words (scripts/repair_exemplars.py).
        return (bool(e.get("answer")) and len(e["stem"]) > 25 and len(opts) == 4
                and (not e.get("has_figure") or bool(e.get("figure_description")))
                and "[...]" not in e["stem"] + "".join(opts) and "[figure]" not in "".join(opts))
    return (bool(e.get("answer")) and len(e["stem"]) > 25 and not _GARBLED.search(e["stem"])
            and len(opts) == 4 and len({str(o).strip() for o in opts}) == 4
            and all(str(o).strip() and str(o).strip()[0] not in ",.;:" for o in opts))


def _steps(e: dict) -> int:
    """Rough length of the printed solution: a proxy for how many steps the item takes."""
    return len(e.get("solution") or "")


def pick_exemplars(section: str, slots: list[SlotSpec], rng: random.Random, k: int = 3,
                   level: str = "reference") -> list[dict]:
    pool = [e for e in exemplars() if e["section"] == section and _intact(e)]
    if section in ("english", "reasoning"):
        # match item type by keyword when possible
        keys = {s.qtype.split("_")[0] for s in slots}
        typed = [e for e in pool if any(k in e["stem"].lower() for k in keys)]
        pool = typed + rng.sample(pool, min(len(pool), 6)) if typed else pool
        # figure items are useless as text anchors
        pool = [e for e in pool if any(o for o in e.get("options") or [])]
    else:
        topics = {s.topic for s in slots}
        same = [e for e in pool if e["topic"] in topics]
        pool = same if len(same) >= k else pool
        if level != "reference" and any(s.difficulty == "hard" for s in slots) and len(pool) >= 2 * k:
            # Most reference items are easy or medium: on a harder paper, anchor hard slots on the longer-worked half.
            pool = sorted(pool, key=_steps, reverse=True)[: max(k, len(pool) // 2)]
        if any(s.qtype == "figure_based" for s in slots):
            figs = [e for e in pool if e.get("figure_description")]
            if figs:  # show one real figure item (with its figure described) next to the others
                pick = rng.choice(figs)
                rest = [e for e in pool if e is not pick and not e.get("figure_description")]
                return [pick] + rng.sample(rest, min(k - 1, len(rest)))
        pool = [e for e in pool if not e.get("figure_description")] or pool
    if not pool:
        return []
    return rng.sample(pool, min(k, len(pool)))


_REACTION_TOPICS = {"General organic chemistry and purification", "Hydrocarbons", "Haloalkanes and haloarenes",
                    "Alcohols, phenols and ethers", "Aldehydes, ketones and carboxylic acids", "Amines and nitrogen compounds",
                    "Biomolecules, polymers and everyday chemistry", "s- and p-block elements", "d- and f-block elements",
                    "Isomerism and stereochemistry"}
_QTYPE_FORMS = {"numerical_mcq": "numeric", "conceptual_mcq": "conceptual", "statement_based": "statements",
                "match_list": "match", "reaction_identify": "reaction", "figure_based": "figure"}


def exemplar_id(e: dict) -> str:
    return f"{e.get('source')}:{e.get('number')}"


def exemplar_form(e: dict) -> str:
    """The kind of real item: numeric / conceptual / statements / match / reaction / figure."""
    low = e["stem"].lower()
    opts = [str(o) for o in e.get("options") or []]
    if e.get("figure_description"):
        return "figure"
    if "list-i" in low or "list i" in low or ("match" in low and "column" in low):
        return "match"
    if re.search(r"assertion|statement[- ]?(i|1)\b|statements?\s*(\(|:)|\b(i|ii|iii)\)|\(i\)\s|\bi\.\s", low):
        return "statements"
    if e.get("topic") in _REACTION_TOPICS and re.search(
            r"xrightarrow|rightarrow|→|product|reagent|\bx\b|major|treated|reacts|heated", low):
        return "reaction"
    if sum(bool(re.match(r"^\s*\$?\s*[-−]?\s*\(?\d", o)) for o in opts) >= 3:
        return "numeric"
    return "conceptual"


def words(text: str) -> int:
    return len(re.sub(r"\$\$.*?\$\$", " ", text or "", flags=re.S).split())


def pick_anchor(section: str, slot: SlotSpec, rng: random.Random, used: set, recent: set) -> dict | None:
    """One real BITSAT question for the slot: same topic and the same kind of item when the papers have one, else the
    same kind of item from another topic of the section, else any item of the topic. The writer copies its form, length
    and voice (not its content), so the paper reads like the real one instead of a uniform 'find the value' set."""
    pool = [e for e in exemplars() if e["section"] == section and _intact(e) and exemplar_id(e) not in used]
    want = _QTYPE_FORMS.get(slot.qtype)
    tiers = [[e for e in pool if e["topic"] == slot.topic and exemplar_form(e) == want],
             [e for e in pool if exemplar_form(e) == want],
             [e for e in pool if e["topic"] == slot.topic]]
    for tier in tiers:
        if tier:
            fresh = [e for e in tier if exemplar_id(e) not in recent] or tier
            return rng.choice(fresh)
    return None


class SectionWriterAgent:
    def __init__(self, client: OpenRouterClient, section: str, level: str, rng: random.Random,
                 recent_anchors: set | None = None):
        self.client = client
        self.section = section
        self.level = level
        self.rng = rng
        self.name = f"writer:{section}"
        self.recent_anchors = recent_anchors or set()
        self.anchor_for: dict[int, dict] = {}  # slot number -> its real-paper anchor (kept across repairs)
        self.used_anchors: set[str] = set()

    def _anchor(self, slot: SlotSpec) -> dict | None:
        if slot.number not in self.anchor_for:
            a = pick_anchor(self.section, slot, self.rng, self.used_anchors, self.recent_anchors)
            if a is None:
                return None
            self.used_anchors.add(exemplar_id(a))
            self.anchor_for[slot.number] = a
        return self.anchor_for[slot.number]

    async def write(self, slots: list[SlotSpec], feedback: str | None = None, fallback: bool = False,
                    avoid: dict[int, list[str]] | None = None) -> dict[int, Question | str]:
        """Return {slot_number: Question or error-string}. avoid: earlier stems per slot that must not be repeated."""
        pcm = self.section in ("physics", "chemistry", "mathematics")
        specs = [s.model_dump() for s in slots]
        if pcm:  # each slot carries its own real-paper anchor in place of a few shared examples
            ex = []
            for d, s in zip(specs, slots):
                a = self._anchor(s)
                if a:
                    d["anchor"] = a
        else:
            ex = pick_exemplars(self.section, slots, self.rng, level=self.level)
        user = writer_user(self.section, self.level, specs, ex, feedback, avoid)
        temperature = config.WRITER_TEMPERATURE if pcm else config.WRITER_TEMPERATURE_VERBAL
        # Items are worked before they are keyed: a small reasoning budget removes most arithmetic and rule slips
        # (and an explicit budget keeps thinking models from choosing a large one for every section). Hard PCM slots
        # on a harder/hardest paper get more, so the writer can build a multi-step item rather than a one-step one.
        effort = config.WRITER_REASONING_EFFORT or None
        model = config.WRITER_MODEL
        if pcm and self.level != "reference" and any(s.difficulty == "hard" for s in slots):
            effort = config.WRITER_REASONING_EFFORT_HARD or effort
            model = config.WRITER_MODEL_HARD or model
        calls = [(model, effort)]
        if fallback:  # last attempts: think longer (or use another model); if that call fails, retry the primary
            calls.insert(0, (config.WRITER_FALLBACK_MODEL or model, config.WRITER_FALLBACK_EFFORT or effort))
        data, err = None, None
        for model, eff in calls:
            try:
                data = await self.client.chat_json(
                    agent=self.name, model=model, system=WRITER_SYSTEM, user=user,
                    max_tokens=(2600 if eff else 1800) * len(slots) + 1500 + (4000 if eff in ("medium", "high") else 0),
                    temperature=temperature, reasoning_effort=eff,
                )
                break
            except LLMError as e:
                err = e
        if data is None:
            return {s.number: f"writer error: {err}" for s in slots}
        items = data.get("questions") or []
        by_num = {}
        for it in items:
            if isinstance(it, dict):
                try:
                    by_num[int(it.get("number"))] = it
                except (TypeError, ValueError):
                    continue
        # If the model renumbered, fall back to positional matching.
        if not all(s.number in by_num for s in slots) and len(items) == len(slots):
            by_num = {s.number: it for s, it in zip(slots, items) if isinstance(it, dict)}
        out: dict[int, Question | str] = {}
        for s in slots:
            it = by_num.get(s.number)
            out[s.number] = self._to_question(s, it) if it else "missing from writer reply"
        return out

    def _to_question(self, slot: SlotSpec, it: dict) -> Question | str:
        opts = it.get("options")
        if not isinstance(opts, list) or len(opts) != 4:
            return "options must be a list of 4"
        opts = [_fix_braces(_PREFIX.sub("", str(o)).strip()) for o in opts]
        ans = str(it.get("answer", "")).strip().upper()[:1]
        if ans not in "ABCD" or not ans:
            return f"invalid answer letter {it.get('answer')!r}"
        fig_svg, fig_desc, spec = None, None, None
        fig = it.get("figure")
        if isinstance(fig, dict) and (fig.get("description") or fig.get("kind")) and not fig.get("svg"):
            # Drawing brief: the figure engine draws it once the question text has been verified.
            desc = str(fig.get("description") or "").strip()
            if len(desc) < 15:
                return "figure description missing or too short to draw from"
            kind = str(fig.get("kind") or "").strip().lower()
            kind = kind if kind in _FIG_KINDS else "diagram"
            smiles = str(fig.get("smiles") or "").strip() or None
            spec = FigureSpec(kind=kind, description=desc, smiles=smiles if kind == "chem" else None)
            fig_desc = desc + (f" (structure drawn from SMILES {spec.smiles})" if spec.smiles else "")
        elif isinstance(fig, dict) and fig.get("svg"):  # legacy: inline SVG written by the model
            fig_svg = sanitize_svg(str(fig["svg"]))
            fig_desc = str(fig.get("description") or "")
            if fig_svg is None:
                return "figure SVG invalid"
        if slot.qtype == "figure_based" and fig_svg is None and spec is None:
            return "figure_based slot without a figure brief (kind + description)"
        stem = _fix_braces(str(it.get("stem") or "").strip())
        stem_meta = fig_desc or None
        q = Question(
            number=slot.number, section=slot.section, topic=slot.topic, subtopic=slot.subtopic, qtype=slot.qtype,
            difficulty=slot.difficulty, bonus=slot.bonus, group=slot.group,
            passage=(str(it["passage"]).strip() if it.get("passage") else None),
            stem=stem, options=opts, answer="ABCD".index(ans), solution=_fix_braces(str(it.get("solution") or "").strip()),
            figure_svg=fig_svg, figure_spec=spec, source="llm",
        )
        if slot.number in self.anchor_for:
            q.anchor = exemplar_id(self.anchor_for[slot.number])
        if stem_meta:
            q.verifier_note = f"figure: {stem_meta}"
        return q

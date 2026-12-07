"""Planner agent (deterministic, no LLM): blueprint + level + seed -> 142 slot specs."""
from __future__ import annotations

import json
import random
from functools import lru_cache

from .. import config
from ..models import Level, SlotSpec


@lru_cache(maxsize=1)
def blueprint() -> dict:
    return json.loads(config.BLUEPRINT_PATH.read_text())


def apportion(weights: list[float], total: int, rng: random.Random, jitter: float = 0.25) -> list[int]:
    """Largest-remainder apportionment with random jitter so papers differ in topic counts slightly."""
    w = [max(0.0, x * (1 + rng.uniform(-jitter, jitter))) for x in weights]
    s = sum(w)
    raw = [x / s * total for x in w]
    counts = [int(r) for r in raw]
    rem = sorted(range(len(w)), key=lambda i: raw[i] - counts[i], reverse=True)
    for i in rem[: total - sum(counts)]:
        counts[i] += 1
    return counts


def _difficulties(mix: dict, n: int, rng: random.Random) -> list[str]:
    levels = ["easy", "medium", "hard"]
    counts = apportion([mix[k] for k in levels], n, rng, jitter=0.0)
    out = [lvl for lvl, c in zip(levels, counts) for _ in range(c)]
    rng.shuffle(out)
    return out


def _weighted_pick(items: list[dict], key: str, rng: random.Random) -> dict:
    return rng.choices(items, weights=[i[key] for i in items], k=1)[0]


def _pcm_slots(section: str, n: int, level: Level, rng: random.Random, start: int, order: str, bonus: bool,
               used_subtopics: set, recent: set = frozenset()) -> list[SlotSpec]:
    bp = blueprint()
    topics = bp["topics"][section]
    counts = apportion([t["w"] for t in topics], n, rng)
    diffs = _difficulties(bp["difficulty_mix"][level][section], n, rng)
    qtypes = bp["qtypes"][section]
    raw = []
    for t, c in zip(topics, counts):
        # Sub-topics not used in this paper come first, and among them those not used in recent papers, so
        # consecutive papers do not ask the same canonical problem again.
        subs = [s for s in t["sub"] if (t["t"], s) not in used_subtopics] or list(t["sub"])
        rng.shuffle(subs)
        subs.sort(key=lambda s: (t["t"], s) in recent)
        for i in range(c):
            sub = subs[i % len(subs)]
            used_subtopics.add((t["t"], sub))
            raw.append((t["t"], sub))
    no_numeric = {(t["t"], s) for t in topics for s in t.get("no_numeric", [])}
    if order == "shuffled":
        rng.shuffle(raw)
    # Keep the reference share of numerical items: descriptive sub-topics cannot carry one, so move the shortfall to
    # computable sub-topics of the same topics (unused here, preferably not used recently either).
    num_w = next((t["w"] for t in qtypes if t["q"] == "numerical_mcq"), 0)
    target = round(n * num_w / sum(t["w"] for t in qtypes))
    computable = sum((tp, sb) not in no_numeric for tp, sb in raw)
    order = list(range(len(raw)))
    rng.shuffle(order)
    for i in order:
        if computable >= target:
            break
        topic, sub = raw[i]
        if (topic, sub) not in no_numeric:
            continue
        t = next(t for t in topics if t["t"] == topic)
        alts = [s for s in t["sub"] if (topic, s) not in no_numeric and (topic, s) not in used_subtopics]
        if not alts:
            continue
        alts.sort(key=lambda s: (topic, s) in recent)
        used_subtopics.add((topic, alts[0]))
        raw[i] = (topic, alts[0])
        computable += 1
    slots = []
    for i, (topic, sub) in enumerate(raw):
        allowed = [t for t in qtypes if topic in t.get("only_topics", [topic])
                   and not (t["q"] == "numerical_mcq" and (topic, sub) in no_numeric)]
        q = _weighted_pick(allowed, "w", rng)["q"]
        link = _link(section, topic, rng) if level != "reference" and diffs[i] == "hard" else None
        slots.append(SlotSpec(number=start + i, section=section, topic=topic, subtopic=sub, qtype=q,
                              difficulty=diffs[i], bonus=bonus, link=link))
    return slots


def _link(section: str, topic: str, rng: random.Random) -> str | None:
    """A second chapter, from a cluster that contains `topic`, for a multi-concept hard item: the real
    hard JEE/BITSAT items join two chapters that meet naturally (charged particle in a field + photoelectric effect,
    equilibrium + thermodynamics), not two random ones."""
    bp = blueprint()
    clusters = [c for c in bp.get("clusters", {}).get(section, []) if topic in c]
    if not clusters:
        return None
    others = sorted({t for c in clusters for t in c if t != topic})
    if not others or rng.random() < 0.25:
        return f"a second, different idea from {topic}"
    return rng.choice(others)


def _english_slots(level: Level, rng: random.Random, start: int) -> list[SlotSpec]:
    bp = blueprint()
    specs = list(bp["english_slots"]) + list(rng.choice(bp["english_tail_variants"]))
    head, tail = specs[:-2], specs[-2:]
    rng.shuffle(head)  # reference papers vary the order of English item types
    specs = head + tail
    diffs = _difficulties(bp["difficulty_mix"][level]["english"], len(specs), rng)
    focus = bp.get("english_focus", {})
    letters = list(bp.get("english_letters", "ABCDEFGHILMNOPRSTUV"))
    rng.shuffle(letters)
    taken: dict[str, set] = {}
    groups: dict[str, str] = {}
    out = []
    for i, s in enumerate(specs):
        desc = s["desc"]
        pool = [f for f in focus.get(s["qtype"], []) if f not in taken.setdefault(s["qtype"], set())]
        if s.get("group") and s["group"] in groups:
            f = groups[s["group"]]  # one passage, one theme
        elif pool:
            f = rng.choice(pool).replace("{L}", letters.pop() if letters else "S")
            taken[s["qtype"]].add(f)
            if s.get("group"):
                groups[s["group"]] = f
        else:
            f = None
        if f:  # varies headwords, grammar points and themes from paper to paper
            desc += f" Focus for this item: {f}."
        out.append(SlotSpec(number=start + i, section="english", topic=s["topic"], subtopic=desc, qtype=s["qtype"],
                            difficulty=diffs[i], group=s.get("group")))
    return out


def _lr_text_slots(n: int, rng: random.Random, recent: set) -> list[tuple[str, dict]]:
    """n verbal-reasoning items as ("gen", name) or ("llm", text_pool entry + variant), with group counts as in the
    2025/2026 papers (blueprint reasoning.composition): every paper has coding, series, an analogy, a classification, a
    missing-number table, syllogisms, a blood relation, a verbal-order item and one 'other' item, and the rest varies."""
    bp = blueprint()["reasoning"]
    groups = bp["composition"]["groups"]
    pool = {e["qtype"]: e for e in bp["text_pool"]}
    counts = {g["group"]: g["min"] for g in groups}
    while sum(counts.values()) < n:
        cands = [g for g in groups if counts[g["group"]] < g["max"] and g.get("extra_w", 1) > 0]
        if not cands:
            cands = [g for g in groups if counts[g["group"]] < g["max"]] or groups
        g = rng.choices(cands, weights=[g.get("extra_w", 1) or 0.1 for g in cands], k=1)[0]
        counts[g["group"]] += 1
    while sum(counts.values()) > n:  # never with the shipped blueprint; keeps the count right if it is edited
        g = max((g for g in groups if counts[g["group"]] > 0), key=lambda g: counts[g["group"]] - g["min"])
        counts[g["group"]] -= 1
    out: list[tuple[str, dict]] = []
    used_variants: set = set()
    for g in groups:
        members = list(g["members"])
        taken: list[dict] = []
        for _ in range(counts[g["group"]]):
            fresh = [m for m in members if m not in taken] or members
            m = rng.choices(fresh, weights=[x["w"] for x in fresh], k=1)[0]
            taken.append(m)
            if "gen" in m:
                out.append(("gen", {"gen": m["gen"]}))
                continue
            e = pool[m["llm"]]
            vs = [v for v in e["variants"] if (e["topic"], v) not in used_variants] or list(e["variants"])
            rng.shuffle(vs)
            vs.sort(key=lambda v: (e["topic"], v) in recent)
            used_variants.add((e["topic"], vs[0]))
            out.append(("llm", {**e, "variant": vs[0]}))
    return out


def _reasoning_slots(level: Level, rng: random.Random, start: int, recent: set = frozenset()) -> list[SlotSpec]:
    bp = blueprint()["reasoning"]
    lo, hi = bp["figure_count_range"]
    pool = list(bp["figure_pool"])
    nfig = rng.randint(min(lo, len(pool)), min(hi, len(pool)))  # one of each picture type, never a repeat
    rng.shuffle(pool)
    pool.sort(key=lambda f: ("Picture items", f["generator"]) in recent)  # kinds the last papers did not use first
    figs = pool[:nfig]
    texts = _lr_text_slots(20 - nfig, rng, recent)
    diffs = _difficulties(blueprint()["difficulty_mix"][level]["reasoning"], 20, rng)
    # Reference papers interleave text and figure items; keep text items mostly first like the references.
    items = [("text", t) for t in texts] + [("fig", f) for f in figs]
    rng.shuffle(items)
    items.sort(key=lambda it: rng.random() + (0.6 if it[0] == "fig" else 0))
    topics = bp.get("gen_topics", {})
    slots = []
    for i, (kind, it) in enumerate(items):
        if kind == "fig":
            slots.append(SlotSpec(number=start + i, section="reasoning", topic=it["topic"], qtype=it["generator"],
                                  subtopic=it["generator"], generator=it["generator"], difficulty=diffs[i]))
        elif it[0] == "gen":
            name = it[1]["gen"]
            slots.append(SlotSpec(number=start + i, section="reasoning", topic=topics.get(name, "Logical reasoning"),
                                  qtype=name, subtopic=name, generator=name, difficulty=diffs[i]))
        else:
            e = it[1]
            slots.append(SlotSpec(number=start + i, section="reasoning", topic=e["topic"], subtopic=e["variant"],
                                  qtype=e["qtype"], difficulty=diffs[i]))
    return slots


def plan(level: Level, seed: int, recent: set | None = None) -> list[SlotSpec]:
    """recent: (topic, subtopic) pairs used by recent papers; the planner prefers other sub-topics."""
    recent = recent or set()
    rng = random.Random(seed)
    bp = blueprint()
    slots: list[SlotSpec] = []
    used: dict[str, set] = {"physics": set(), "chemistry": set(), "mathematics": set()}
    for sec in bp["sections"]:
        sid, start, count = sec["id"], sec["start"], sec["count"]
        if sid in used:
            slots += _pcm_slots(sid, count, level, rng, start, sec["order"], False, used[sid], recent)
        elif sid == "english":
            slots += _english_slots(level, rng, start)
        else:
            slots += _reasoning_slots(level, rng, start, recent)
    n = 131
    for sid in bp["bonus_order"]:
        sec = next(s for s in bp["sections"] if s["id"] == sid)
        bonus = _pcm_slots(sid, sec["bonus"], level, rng, n, "shuffled", True, used[sid], recent)
        slots += bonus
        n += len(bonus)
    assert [s.number for s in slots] == list(range(1, 143)), "planner numbering broken"
    return slots

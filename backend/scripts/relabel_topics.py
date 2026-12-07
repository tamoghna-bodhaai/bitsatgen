"""Re-label the topic of every physics/chemistry/maths/LR reference question with the blueprint's topic names.

The vision re-extraction (reextract_reference.py) carried page-level topic guesses onto items, so a G.P. question, a
complex-number question and an integral were all filed under "Sets, relations and functions". The labels matter
twice: the writer is shown same-topic exemplars, and the blueprint topic weights are audited against them.
One luna call per batch of items, cached in data/reference/vision_cache/topics_<section>_<n>.json.

Run (from backend/):  ../.venv/bin/python -m scripts.relabel_topics [--dry]
"""
from __future__ import annotations

import asyncio
import json
import sys
from collections import Counter

from app.agents.planner import blueprint
from app.llm.openrouter import CostLedger, OpenRouterClient
from scripts.reextract_reference import CACHE, MODEL
from scripts.repair_exemplars import DEST

BATCH = 25

SYSTEM = """You classify BITSAT questions by syllabus topic. You get a list of allowed topic names and a numbered
list of questions. For each question pick the ONE allowed topic it mainly tests (the concept needed to solve it, not
words that merely appear in it: an area bounded by two circles is "Area under curves", a limit of a trigonometric
expression is "Limits and continuity"). Use the topic names exactly as given.
Return JSON: {"labels": [{"i": <question index>, "topic": "<allowed topic>"}, ...]} with one entry per question."""


def topics_for(section: str) -> list[str]:
    bp = blueprint()
    if section == "reasoning":
        r = bp["reasoning"]
        return list(dict.fromkeys([t["topic"] for t in r["text_pool"]] + [f["topic"] for f in r["figure_pool"]]
                                  + ["Mirror and water images", "Other reasoning"]))
    return [t["t"] for t in bp["topics"][section]]


async def label(client: OpenRouterClient, section: str, k: int, batch: list[tuple[int, dict]], allowed: list[str]):
    cache = CACHE / f"topics_{section}_{k:02d}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    lines = [f"[{i}] {' '.join(r['stem'].split())[:500]}  Options: {' | '.join(r.get('options') or [])[:200]}"
             + (f"  [Figure: {r['figure_description'][:200]}]" if r.get("figure_description") else "")
             for i, r in batch]
    user = f"Allowed topics ({section}):\n" + "\n".join(f"- {t}" for t in allowed) + "\n\nQuestions:\n" + "\n".join(lines)
    data = await client.chat_json(agent="relabel", model=MODEL, system=SYSTEM, user=user, max_tokens=4000,
                                  temperature=0.0, reasoning_effort="low")
    cache.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    return data


async def main(args: list[str]) -> None:
    rows = [json.loads(line) for line in DEST.read_text().splitlines() if line.strip()]
    jobs = []
    for section in ("physics", "chemistry", "mathematics", "reasoning"):
        items = [(i, r) for i, r in enumerate(rows) if r["section"] == section]
        for k in range(0, len(items), BATCH):
            jobs.append((section, k // BATCH, items[k:k + BATCH]))
    print(f"{len(jobs)} batches, {sum(len(b) for _, _, b in jobs)} questions", file=sys.stderr)
    if "--dry" in args:
        return
    ledger = CostLedger(hard_cap=0.10)
    client = OpenRouterClient(ledger, concurrency=6)
    try:
        replies = await asyncio.gather(*(label(client, s, k, b, topics_for(s)) for s, k, b in jobs),
                                       return_exceptions=True)
    finally:
        await client.aclose()
    changed, kept = Counter(), Counter()
    for (section, _, batch), reply in zip(jobs, replies):
        allowed = set(topics_for(section))
        got = {}
        if not isinstance(reply, BaseException):
            for it in reply.get("labels") or []:
                if isinstance(it, dict) and it.get("topic") in allowed:
                    got[int(it.get("i", -1))] = it["topic"]
        for i, r in batch:
            if i in got:
                changed[section] += got[i] != r.get("topic")
                r["topic"] = got[i]
            else:
                kept[section] += 1  # no valid label: keep the old one
    with DEST.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"changed {dict(changed)}; unlabelled (kept old) {dict(kept)}; spent ${ledger.total:.4f}", file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))

"""Recover the reference questions that reextract_reference.py had to leave out of the writer's examples.

Two kinds are repaired, one luna call per question (cached in data/reference/vision_cache/fix_*.json):
  - cut off: the PDFs clip the right edge of each column, so a word or a few letters are missing ("soothe[...]").
    The PDF's text layer often still holds them; otherwise only an unambiguous word is restored, never a number.
  - figure: a physics/chemistry/maths question that depends on a diagram gets a written description of it, so it
    can stand as an example for figure slots. LR picture questions stay out (the generator writes text LR only).
An item is changed only when every gap is filled; the rest stay excluded.

Run (from backend/):  ../.venv/bin/python -m scripts.repair_exemplars [--dry]
"""
from __future__ import annotations

import asyncio
import base64
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

from app.llm.openrouter import CostLedger, OpenRouterClient
from scripts.reextract_reference import CACHE, MODEL, _clean

BACKEND = Path(__file__).resolve().parent.parent
REF = BACKEND / "data" / "reference"
DEST = BACKEND / "data" / "exemplars.jsonl"

SYSTEM = """You repair one question transcribed from a scanned BITSAT paper. The scan clips the right edge of each
column, so some words were cut and marked [...]. You get the transcription (JSON), the PDF's own text layer for the
page(s) (plain text, maths may be missing from it, line breaks may split words) and, for figure questions, the page
image(s).
Return JSON: {"stem": "...", "options": ["...","...","...","..."], "solution": "...", "figure_description": "..." or null,
"complete": true|false}
- Fill each [...] with the exact missing text when the text layer shows it, or when it is a cut word or a common word
  that the sentence fixes beyond doubt (e.g. "fu[...]ther" -> "further", "can be distinctly h[...] by" -> "heard by").
  Never invent a number, symbol, formula or option: if such a gap cannot be read from the text layer, leave [...]
  and set "complete": false. Change nothing else; keep the LaTeX as it is.
- If the question depends on a figure, write "figure_description": a draftsman's brief of the figure (every label,
  value, unit, direction, connection and relative position) so that the question can be solved from stem plus brief.
  Describe only the figure printed with the question, never one printed in the solution, and do not reveal the answer.
  If the figure is unreadable, or the options themselves are pictures, set "complete": false. Otherwise null.
- "complete": true only if no [...] remains and any needed figure is fully described."""


def _pages_of(source: str, number: int) -> list[int]:
    """0-based pages whose transcription holds the question (and the next page, for a continuation)."""
    pages = []
    for f in sorted(CACHE.glob(f"{source}_p*.json")):
        items = json.loads(f.read_text())
        if any(str(it.get("number")) == str(number) for it in items if isinstance(it, dict)):
            pages.append(int(f.stem.rsplit("_p", 1)[1]) - 1)
    if pages:
        nxt = CACHE / f"{source}_p{pages[-1] + 2:02d}.json"
        if nxt.exists() and any(it.get("number") is None for it in json.loads(nxt.read_text()) if isinstance(it, dict)):
            pages.append(pages[-1] + 1)
    return pages[:3]


def _needs(row: dict) -> str | None:
    text = row["stem"] + "".join(row.get("options") or [])
    if len(row.get("options") or []) != 4 or not row.get("answer"):
        return None
    if row.get("has_figure"):
        return "figure" if row["section"] in ("physics", "chemistry", "mathematics") else None
    return "cut" if "[...]" in text else None


async def repair(client: OpenRouterClient, row: dict, kind: str) -> dict | None:
    cache = CACHE / f"fix_{row['source']}_q{row['number']:03d}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    pages = _pages_of(row["source"], row["number"])
    if not pages:
        return None
    with pymupdf.open(REF / f"{row['source']}.pdf") as doc:
        layer = "\n\n".join(f"[page {p + 1}]\n{doc[p].get_text()}" for p in pages)
        images = [base64.b64encode(doc[p].get_pixmap(dpi=150).tobytes("png")).decode() for p in pages] \
            if kind == "figure" else []
    item = {k: row.get(k) for k in ("number", "stem", "options", "solution")}
    user = [{"type": "text", "text": f"Question {row['number']} ({row['section']}, {kind}).\nTranscription:\n"
                                     f"{json.dumps(item, ensure_ascii=False)}\n\nText layer:\n{layer[:9000]}"}]
    user += [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + b}} for b in images]
    data = await client.chat_json(agent="repair", model=MODEL, system=SYSTEM, user=user, max_tokens=6000,
                                  temperature=0.0, reasoning_effort="low")
    cache.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    return data


_NUM = re.compile(r"\d+(?:\.\d+)?")
_FIG_REF = re.compile(r"figure|shown|diagram|graph|given below|adjacent|circuit", re.I)


def _flat(text: str) -> str:
    """Text without LaTeX markup and spaces, so '$4\\ \\mathrm{N}$' and '4 N' compare equal."""
    text = re.sub(r"\\(?:mathrm|text|rm|left|right|,|;|!| )", "", text)
    return re.sub(r"[\s${}\\]", "", text)


def _insertions(before: str, after: str) -> list[tuple[str, str, str]]:
    """(left context, inserted text, right context) for the text the repair put in place of each gap, flattened."""
    sm = difflib.SequenceMatcher(None, before, after, autojunk=False)
    return [(_flat(after[:j1])[-3:], _flat(after[j1:j2]), _flat(after[j2:])[:3])
            for op, _, _, j1, j2 in sm.get_opcodes() if op in ("insert", "replace")]


def _found(ins: tuple[str, str, str], src: str) -> bool:
    """A long insertion must occur in the source; a short one ('4') together with a neighbour ('is4' or '4N')."""
    left, t, right = ins
    return (len(t) >= 3 and t in src) or left + t in src or t + right in src


def _source_text(row: dict) -> str:
    """What a filled-in number may come from: the PDF text layer of the question's pages and its printed solution."""
    with pymupdf.open(REF / f"{row['source']}.pdf") as doc:
        layer = " ".join(doc[p].get_text() for p in _pages_of(row["source"], row["number"]))
    return layer + " " + (row.get("solution") or "")


def apply(row: dict, fix: dict | None) -> bool:
    if not fix or not fix.get("complete"):
        return False
    stem, opts = _clean(fix.get("stem")), [_clean(o) for o in fix.get("options") or []]
    desc = _clean(fix.get("figure_description")) if fix.get("figure_description") else ""
    if len(opts) != 4 or "[...]" in stem + "".join(opts) or len(stem) < 0.8 * len(row["stem"].replace("[...]", "")):
        return False  # a reply that dropped text or kept a gap is not used
    # Text with a number that was not in the transcription must be printed in the PDF's text layer or the solution:
    # the model is told never to infer one, and an inferred value (however plausible) is not the real question.
    inserted = [i for i in _insertions(row["stem"] + " | " + " | ".join(row["options"]),
                                        stem + " | " + " | ".join(opts)) if _NUM.search(i[1])]
    if inserted:
        src = _flat(_source_text(row))
        if not all(_found(i, src) for i in inserted):
            return False
    if row.get("has_figure") and len(desc) < 30:
        if _FIG_REF.search(stem):
            return False
        row["has_figure"] = False  # the model found the question complete without its picture (e.g. a solution figure)
    row.update(stem=stem, options=opts, repaired=True)
    if fix.get("solution"):
        row["solution"] = _clean(fix["solution"])[:800]
    if desc:
        row["figure_description"] = desc[:700]
    return True


async def main(args: list[str]) -> None:
    rows = [json.loads(line) for line in DEST.read_text().splitlines() if line.strip()]
    todo = [(r, k) for r in rows if (k := _needs(r))]
    print(f"{len(todo)} to repair: {sum(k == 'cut' for _, k in todo)} cut off, "
          f"{sum(k == 'figure' for _, k in todo)} figure", file=sys.stderr)
    if "--dry" in args:
        return
    ledger = CostLedger(hard_cap=0.30)
    client = OpenRouterClient(ledger, concurrency=6)
    try:
        fixes = await asyncio.gather(*(repair(client, r, k) for r, k in todo), return_exceptions=True)
    finally:
        await client.aclose()
    done = {"cut": 0, "figure": 0}
    for (r, k), fx in zip(todo, fixes):
        if not isinstance(fx, BaseException) and apply(r, fx):
            done[k] += 1
    with DEST.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"repaired {done['cut']} cut-off and {done['figure']} figure items (spent ${ledger.total:.4f})",
          file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))

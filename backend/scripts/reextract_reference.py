"""Re-extract the reference papers with a vision model, keeping the maths (as LaTeX) that pdftotext drops.

Each page is rendered to an image and transcribed by gpt-6-luna. Questions that run over a page break are joined.
Section and topic tagging reuse ingest_reference. Page replies are cached, so a rerun only pays for missing pages.

Run (from backend/):  ../.venv/bin/python -m scripts.reextract_reference data/reference/*.pdf [--pages 2025_s1:2]
Then run scripts.repair_exemplars: this script rewrites data/exemplars.jsonl, and the repair pass (cached, free on a
rerun) restores the cut-off and figure items. Then run scripts.relabel_topics (also cached) to give every item a
blueprint topic name.
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import sys
from pathlib import Path

import pymupdf

from app.llm.openrouter import CostLedger, OpenRouterClient
from scripts.ingest_reference import guess_topic, section_for

BACKEND = Path(__file__).resolve().parent.parent
CACHE = BACKEND / "data" / "reference" / "vision_cache"
MODEL = "openai/gpt-6-luna"

SYSTEM = """You transcribe pages of a solved BITSAT exam paper (two columns: read the left column top to bottom, then
the right column). Return JSON: {"items": [...]}, one item per question or question fragment on the page, in reading
order. Each item:
  "number": the printed question number, or null for the continuation of a question begun on the previous page
            (text at the top of the page before the first numbered question),
  "stem": the question text exactly as printed, with ALL mathematics, chemical formulae, units and symbols in LaTeX
          inside $...$ (e.g. $\\frac{4Mg}{k}$, $_{1}^{2}\\mathrm{X}$, $42^\\circ$, $\\mathrm{EL^2M^{-5}G^{-2}}$),
          and any passage, statements or table included as text ("" for a continuation that starts at the options),
  "options": the printed options (A)-(D) in order, without the letters, maths in LaTeX (only those on this page),
  "answer": the letter after "Correct Option:" if it is on this page, else null,
  "solution": the printed solution text if any (maths in LaTeX), else "",
  "has_figure": true if the question or an option depends on a diagram, graph or picture.
Rules: copy, never solve or correct; do not invent text that is cut off at the page edge, mark the gap with [...];
ignore headers, footers, logos and URLs."""


def render(pdf: Path, page: int) -> str:
    with pymupdf.open(pdf) as doc:
        png = doc[page].get_pixmap(dpi=150).tobytes("png")
    return "data:image/png;base64," + base64.b64encode(png).decode()


async def page_items(client: OpenRouterClient, pdf: Path, page: int) -> list[dict]:
    cache = CACHE / f"{pdf.stem}_p{page + 1:02d}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    user = [{"type": "text", "text": f"Page {page + 1} of {pdf.stem}. Transcribe it."},
            {"type": "image_url", "image_url": {"url": render(pdf, page)}}]
    data = await client.chat_json(agent="reextract", model=MODEL, system=SYSTEM, user=user, max_tokens=12000,
                                  temperature=0.0, reasoning_effort="low")
    items = [it for it in data.get("items") or [] if isinstance(it, dict)]
    CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(items, ensure_ascii=False, indent=1))
    return items


# The model sometimes writes a LaTeX backslash as the JSON escape \u0000 (and ℓ as \u001b); a single-backslash \f,
# \b, \t or \r command arrives as that control character.
_CTRL = {"\x00": "\\", "\x1b": "\\ell ", "\x0c": "\\f", "\x08": "\\b", "\t": "\\t", "\r": "\\r"}


def _clean(text) -> str:
    text = str(text or "")
    for k, v in _CTRL.items():
        text = text.replace(k, v)
    text = re.sub(r"[\x00-\x09\x0b-\x1f]", "", text).replace("\\ell  ", "\\ell ")
    text = re.sub(r"\\\\(?=[A-Za-z])", r"\\", text)  # "\\mathrm" written for "\mathrm"
    # source tags of the coaching site's question bank, e.g. "[2019 : 11 Jan Shift 1]" or "[JEE Main 2021]"
    return re.sub(r"\s*[-–:]*\s*\[(?:[^\]]*\b(?:19|20)\d\d\b[^\]]*)\]", "", text).strip()


def _clean_item(it: dict) -> dict:
    it = dict(it)
    for k in ("stem", "solution"):
        it[k] = _clean(it.get(k))
    it["options"] = [_clean(o) for o in it.get("options") or []]
    return it


def merge(pdf_stem: str, pages: list[list[dict]]) -> list[dict]:
    pages = [[_clean_item(it) for it in items] for items in pages]
    qs: dict[int, dict] = {}
    last: dict | None = None
    for items in pages:
        for it in items:
            num = it.get("number")
            try:
                num = int(num) if num is not None else None
            except (TypeError, ValueError):
                num = None
            opts = [str(o).strip() for o in it.get("options") or [] if str(o).strip()]
            if num is None or not (1 <= num <= 130):
                if last is None:
                    continue
                if it.get("stem") and not last["options"]:
                    last["stem"] = (last["stem"] + " " + str(it["stem"]).strip()).strip()
                last["options"] = (last["options"] + opts)[:4]
                last["answer"] = last["answer"] or it.get("answer")
                last["solution"] = (last["solution"] + " " + str(it.get("solution") or "")).strip()
                last["has_figure"] = last["has_figure"] or bool(it.get("has_figure"))
                continue
            last = qs.setdefault(num, {"number": num, "stem": "", "options": [], "answer": None, "solution": "",
                                       "has_figure": False})
            last["stem"] = (last["stem"] + " " + str(it.get("stem") or "").strip()).strip()
            last["options"] = (last["options"] + opts)[:4]
            last["answer"] = last["answer"] or it.get("answer")
            last["solution"] = (last["solution"] + " " + str(it.get("solution") or "")).strip()
            last["has_figure"] = last["has_figure"] or bool(it.get("has_figure"))
    out = []
    for n in sorted(qs):
        q = qs[n]
        ans = str(q["answer"] or "").strip().upper()[:1]
        sec = section_for(n)
        stem = re.sub(r"\s+", " ", q["stem"]).strip()
        out.append({"source": pdf_stem, "number": n, "section": sec,
                    "topic": guess_topic(sec, stem + " " + q["solution"][:200]), "stem": stem[:1500],
                    "options": q["options"], "answer": ans if ans in ("A", "B", "C", "D") else None,
                    "solution": re.sub(r"\s+", " ", q["solution"])[:800], "has_figure": q["has_figure"],
                    "extraction": "vision"})
    return out


async def main(args: list[str]) -> None:
    only = None
    if "--pages" in args:
        i = args.index("--pages")
        stem, pg = args[i + 1].split(":")
        only = (stem, int(pg) - 1)
        args = args[:i] + args[i + 2:]
    ledger = CostLedger(hard_cap=3.0)
    client = OpenRouterClient(ledger, concurrency=6)
    rows = []
    try:
        for p in map(Path, args):
            with pymupdf.open(p) as doc:
                n = doc.page_count
            pages = [only[1]] if only else list(range(n))
            if only and p.stem != only[0]:
                continue
            items = await asyncio.gather(*(page_items(client, p, i) for i in pages))
            qs = merge(p.stem, items)
            print(f"{p.stem}: {len(qs)} questions, {sum(1 for q in qs if q['answer'])} keyed, "
                  f"{sum(1 for q in qs if len(q['options']) == 4)} with 4 options (spent ${ledger.total:.4f})",
                  file=sys.stderr)
            rows += qs
    finally:
        await client.aclose()
    if only:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return
    dest = BACKEND / "data" / "exemplars.jsonl"
    with dest.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} exemplars -> {dest} (total ${ledger.total:.4f})", file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))

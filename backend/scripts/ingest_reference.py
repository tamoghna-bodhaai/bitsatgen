"""One-time ingestion of the reference BITSAT papers.

Splits each PDF (pdftotext) into questions, tags section by question number (the reference
pattern is fixed: P 1-30, C 31-60, E 61-70, LR 71-90, M 91-130) and topic by keyword match
against blueprint topics, then writes data/exemplars.jsonl.

Exemplars serve two purposes only: style anchors for writers, and the uniqueness index
(generated questions must not resemble reference questions). Nothing is copied into papers.

Run:  python -I backend/scripts/ingest_reference.py backend/data/reference/*.pdf
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
BLUEPRINT = json.loads((BACKEND / "data" / "blueprint.json").read_text())

NOISE = re.compile(r"^(\d{2}/\d{2}/\d{4}, \d{1,2}:\d{2}|eSaral|https?://\S+|\d+/\d+|BITSAT Solved Paper.*|​|\s*)$")
QSTART = re.compile(r"^\s*(\d{1,3})\.\s+(.*)")


def section_for(n: int) -> str:
    if n <= 30:
        return "physics"
    if n <= 60:
        return "chemistry"
    if n <= 70:
        return "english"
    if n <= 90:
        return "reasoning"
    return "mathematics"


def keywords(topic: dict) -> set[str]:
    words = re.findall(r"[a-z]{4,}", (topic["t"] + " " + " ".join(topic.get("sub", []))).lower())
    stop = {"with", "from", "and", "the", "type", "types", "between", "under", "using", "properties", "equation", "equations"}
    return {w for w in words if w not in stop}


TOPIC_KW = {
    sec: [(t["t"], keywords(t)) for t in topics] for sec, topics in BLUEPRINT["topics"].items()
}


def guess_topic(section: str, text: str) -> str:
    if section == "english":
        return "English"
    if section == "reasoning":
        return "Reasoning"
    low = text.lower()
    best, best_score = TOPIC_KW[section][0][0], 0
    for name, kws in TOPIC_KW[section]:
        score = sum(1 for k in kws if k in low)
        if score > best_score:
            best, best_score = name, score
    return best


def pdf_lines(pdf: Path) -> list[str]:
    """Text lines in reading order: left column then right column, page by page."""
    import pymupdf

    lines: list[str] = []
    with pymupdf.open(pdf) as doc:
        for page in doc:
            mid = page.rect.width / 2
            blocks = [b for b in page.get_text("blocks") if b[6] == 0]
            left = sorted((b for b in blocks if b[0] < mid - 10), key=lambda b: b[1])
            right = sorted((b for b in blocks if b[0] >= mid - 10), key=lambda b: b[1])
            for b in left + right:
                lines.extend(b[4].splitlines())
    return lines


def extract(pdf: Path) -> list[dict]:
    lines = [ln.rstrip() for ln in pdf_lines(pdf) if not NOISE.match(ln.strip())]
    blocks: list[tuple[int, list[str]]] = []
    expected = 1
    for ln in lines:
        m = QSTART.match(ln)
        # Only accept a question start near the expected number, so list items inside
        # questions ("1. Drive vehicle") do not split blocks.
        if m and abs(int(m.group(1)) - expected) <= 3 and int(m.group(1)) <= 130:
            blocks.append((int(m.group(1)), [m.group(2)]))
            expected = int(m.group(1)) + 1
        elif blocks:
            blocks[-1][1].append(ln)

    out = []
    for n, body in blocks:
        joined = "\n".join(body)
        stem_part, _, rest = joined.partition("Correct Option:")
        ans = re.match(r"\s*([A-D])", rest)
        solution = rest.partition("Solution:")[2].strip()
        stem = re.split(r"\n\s*\(A\)", stem_part, maxsplit=1)[0]
        options = re.findall(r"\(([A-D])\)\s*([^\n(]*)", stem_part)
        section = section_for(n)
        stem_clean = re.sub(r"\s+", " ", stem.replace("​", " ")).strip()
        stem_clean = re.sub(r"(\w)\u2010 (\w)", r"\1\2", stem_clean)  # re-join words hyphenated at line ends
        out.append(
            {
                "source": pdf.stem,
                "number": n,
                "section": section,
                "topic": guess_topic(section, stem_clean + " " + solution[:200]),
                "stem": stem_clean[:1200],
                "options": [o[1].strip() for o in options[:4]],
                "answer": ans.group(1) if ans else None,
                "solution": re.sub(r"\s+", " ", solution)[:800],
            }
        )
    return out


def main(paths: list[str]) -> None:
    rows = []
    for p in paths:
        qs = extract(Path(p))
        print(f"{p}: {len(qs)} questions", file=sys.stderr)
        rows.extend(qs)
    dest = BACKEND / "data" / "exemplars.jsonl"
    with dest.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} exemplars -> {dest}", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])

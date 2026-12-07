"""Renderer agent: Paper -> {question_paper, answer_key, solutions} x {pdf, docx}."""
from __future__ import annotations

import asyncio
from pathlib import Path

from ..models import Paper
from .docx import write_docx
from .html import VARIANTS, render_html
from .pdf import html_files_to_pdf


async def render_all(paper: Paper, outdir: Path, emit=None) -> dict:
    async def step(name: str, done: int) -> None:
        if emit:
            r = emit({"type": "render", "file": name, "done": done, "total": 2 * len(VARIANTS),
                      "message": f"Rendered {name}"})
            if asyncio.iscoroutine(r):
                await r

    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "paper.json").write_text(paper.model_dump_json(indent=1), encoding="utf-8")  # saved first: never lose a paid run
    files: dict[str, dict[str, str]] = {}
    jobs = []
    for v in VARIANTS:
        html_path = outdir / f"{v}.html"
        html_path.write_text(render_html(paper, v), encoding="utf-8")
        jobs.append((html_path, outdir / f"{v}.pdf", paper.title))
        files[v] = {"html": html_path.name, "pdf": f"{v}.pdf", "docx": f"{v}.docx"}
    n = 0

    async def pdf_done(name: str) -> None:
        nonlocal n
        n += 1
        await step(name, n)

    katex_errors = await html_files_to_pdf(jobs, on_done=pdf_done)
    loop = asyncio.get_running_loop()
    for v in VARIANTS:
        await loop.run_in_executor(None, write_docx, paper, v, outdir / f"{v}.docx")
        n += 1
        await step(f"{v}.docx", n)
    (outdir / "paper.json").write_text(paper.model_dump_json(indent=1), encoding="utf-8")
    return {"files": files, "katex_errors": katex_errors}

"""Renderer agent: Paper -> {question_paper, answer_key, solutions} x {pdf, docx}."""
from __future__ import annotations

import asyncio
from pathlib import Path

from ..models import Paper
from .docx import write_docx
from . import brand as branding
from .html import VARIANTS, render_html
from .pdf import PdfJob, html_files_to_pdf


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
        header, footer, margins = branding.pdf_layout(paper.brand, branding.make_ctx(paper, VARIANTS[v]))
        jobs.append(PdfJob(html_path, outdir / f"{v}.pdf", header, footer, margins,
                           branding.watermark_svg(paper.brand, branding.logo_png_data_url(paper.brand))))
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


async def render_sample_pdf(brand, variant: str = "question_paper") -> bytes:
    """A short sample paper typeset with `brand`, for the brand editor."""
    import tempfile

    paper = branding.sample_paper()
    paper.brand = brand
    with tempfile.TemporaryDirectory() as tmp:
        html_path, pdf_path = Path(tmp) / "sample.html", Path(tmp) / "sample.pdf"
        html_path.write_text(render_html(paper, variant), encoding="utf-8")
        header, footer, margins = branding.pdf_layout(brand, branding.make_ctx(paper, VARIANTS[variant]))
        await html_files_to_pdf([PdfJob(html_path, pdf_path, header, footer, margins,
                                        branding.watermark_svg(brand, branding.logo_png_data_url(brand)))])
        return pdf_path.read_bytes()

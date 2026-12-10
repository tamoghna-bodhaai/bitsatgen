"""HTML -> PDF with headless Chromium (Playwright): the same engine that produced the reference PDFs."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from playwright.async_api import Browser, async_playwright


async def _launch(pw) -> Browser:
    try:
        return await pw.chromium.launch()
    except Exception:
        # Bundled browser not installed for this Playwright version: fall back to system Chrome.
        return await pw.chromium.launch(channel="chrome")


@dataclass
class PdfJob:
    html: Path
    pdf: Path
    header: str  # Chromium header/footer templates (see render/brand.py pdf_layout)
    footer: str
    margins: dict
    watermark_svg: str = ""  # stamped behind every page after printing


def stamp_watermark(pdf_path: Path, svg: str) -> None:
    """Put the (vector) watermark behind the content of every page."""
    import cairosvg
    import pymupdf

    wm = pymupdf.open("pdf", cairosvg.svg2pdf(bytestring=svg.encode()))
    doc = pymupdf.open(str(pdf_path))
    for page in doc:
        page.show_pdf_page(page.rect, wm, 0, overlay=False)
    doc.save(str(pdf_path) + ".tmp", garbage=3, deflate=True)
    doc.close()
    Path(str(pdf_path) + ".tmp").replace(pdf_path)


async def html_files_to_pdf(jobs: list[PdfJob], on_done=None) -> dict[str, int]:
    """Returns KaTeX error counts per pdf name."""
    errors: dict[str, int] = {}
    async with async_playwright() as pw:
        browser = await _launch(pw)
        try:
            for job in jobs:
                page = await browser.new_page()
                await page.goto(job.html.resolve().as_uri(), wait_until="load")
                await page.wait_for_function("window.__ready === true", timeout=60000)
                errors[job.pdf.name] = await page.evaluate("window.__katexErrors || 0")
                await page.pdf(
                    path=str(job.pdf), format="A4", print_background=True, display_header_footer=True,
                    header_template=job.header, footer_template=job.footer, margin=job.margins,
                )
                await page.close()
                if job.watermark_svg:
                    stamp_watermark(job.pdf, job.watermark_svg)
                if on_done:
                    await on_done(job.pdf.name)
        finally:
            await browser.close()
    return errors

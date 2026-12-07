"""HTML -> PDF with headless Chromium (Playwright): the same engine that produced the reference PDFs."""
from __future__ import annotations

from pathlib import Path

from playwright.async_api import Browser, async_playwright


async def _launch(pw) -> Browser:
    try:
        return await pw.chromium.launch()
    except Exception:
        # Bundled browser not installed for this Playwright version: fall back to system Chrome.
        return await pw.chromium.launch(channel="chrome")


async def html_files_to_pdf(jobs: list[tuple[Path, Path, str]], on_done=None) -> dict[str, int]:
    """jobs: (html_path, pdf_path, footer_title). Returns KaTeX error counts per pdf name."""
    errors: dict[str, int] = {}
    async with async_playwright() as pw:
        browser = await _launch(pw)
        try:
            for html_path, pdf_path, title in jobs:
                page = await browser.new_page()
                await page.goto(html_path.resolve().as_uri(), wait_until="load")
                await page.wait_for_function("window.__ready === true", timeout=60000)
                errors[pdf_path.name] = await page.evaluate("window.__katexErrors || 0")
                footer = (
                    '<div style="font-size:7.5pt;width:100%;padding:0 11mm;display:flex;justify-content:space-between;'
                    f'font-family:serif;color:#444"><span>{title}</span>'
                    '<span>Page <span class="pageNumber"></span> / <span class="totalPages"></span></span></div>'
                )
                await page.pdf(
                    path=str(pdf_path), format="A4", print_background=True, display_header_footer=True,
                    header_template="<div></div>", footer_template=footer,
                    margin={"top": "12mm", "bottom": "14mm", "left": "11mm", "right": "11mm"},
                )
                await page.close()
                if on_done:
                    await on_done(pdf_path.name)
        finally:
            await browser.close()
    return errors

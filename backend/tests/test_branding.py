"""Institute branding: templates, HTML/PDF header-footer-watermark, DOCX header/footer/masthead, storage."""
from __future__ import annotations

import asyncio
import base64
import zipfile

import pytest
from pydantic import ValidationError

from app.models import Band, Brand, Watermark
from app.render import brand as branding
from app.render.docx import write_docx
from app.render.html import render_html
from app.store import Store

LOGO_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect width="80" height="80" rx="12" '
            'fill="#334155"/></svg>')
LOGO = "data:image/svg+xml;base64," + base64.b64encode(LOGO_SVG.encode()).decode()


def make_brand(template: str = "classic_center", **kw) -> Brand:
    t = branding.TEMPLATES[template]
    fields = dict(name="Test", institute="Vidya Institute", tagline="Mock series 2027", logo=LOGO, template=template,
                  masthead=t["masthead"], header=Band(**t["header"]), footer=Band(**t["footer"]),
                  watermark=Watermark(**t["watermark"]), accent="#334155")
    fields.update(kw)
    return Brand(**fields)


def sample(brand: Brand | None):
    p = branding.sample_paper("Practice Set 4")
    p.brand = brand
    return p


@pytest.mark.parametrize("tid", list(branding.TEMPLATES))
def test_every_template_lays_out_header_and_footer(tid):
    b = make_brand(tid)
    head, foot, margins = branding.pdf_layout(b, branding.make_ctx(sample(b), "Question Paper"))
    for band, tpl in ((b.header, head), (b.footer, foot)):
        if band.empty:
            assert tpl == "<div></div>"
        if "page" in band.slots():
            assert 'class="pageNumber"' in tpl and 'class="totalPages"' in tpl
        if "institute" in band.slots() or "logo_institute" in band.slots():
            assert "Vidya Institute" in tpl
    assert float(margins["top"].rstrip("mm")) >= 12


def test_unbranded_pdf_footer_matches_old_layout():
    p = sample(None)
    head, foot, margins = branding.pdf_layout(None, branding.make_ctx(p, "Answer Key"))
    assert head == "<div></div>"
    assert "Practice Set 4" in foot and "pageNumber" in foot
    assert margins == {"top": "12mm", "bottom": "14mm", "left": "11mm", "right": "11mm"}


def test_custom_text_and_names_are_escaped():
    b = make_brand("split_band", institute="A&B <School>",
                   footer=Band(left="custom", right="page", custom_text="<script>x</script>"))
    _, foot, _ = branding.pdf_layout(b, branding.make_ctx(sample(b), "Question Paper"))
    assert "<script>" not in foot and "&lt;script&gt;" in foot
    assert "A&amp;B &lt;School&gt;" in branding.masthead_html(make_brand(institute="A&B <School>"))


def test_brand_rejects_bad_logo_and_colour():
    with pytest.raises(ValidationError):
        make_brand(logo="data:text/html;base64,PHNjcmlwdD4=")
    with pytest.raises(ValidationError):
        make_brand(accent="red")


def test_watermark_svg_variants():
    text = branding.watermark_svg(make_brand(watermark=Watermark(kind="text", text="CONFIDENTIAL")))
    assert "CONFIDENTIAL" in text and "rotate(-45" in text and 'opacity="0.080"' in text
    tiled = branding.watermark_svg(make_brand(watermark=Watermark(kind="text", placement="tiled")))
    assert tiled.count("<text") == 15
    assert "<image" in branding.watermark_svg(make_brand(watermark=Watermark(kind="logo")))
    assert branding.watermark_svg(make_brand(logo=None, watermark=Watermark(kind="logo"))) == ""
    assert branding.watermark_svg(None) == ""


def test_html_masthead_and_screen_bands():
    b = make_brand("letterhead_left", watermark=Watermark(kind="text", text="DRAFT"))
    html = render_html(sample(b), "question_paper")
    assert 'class="bm bm-logo_left"' in html and "Vidya Institute" in html
    assert "DRAFT" not in html  # print: the watermark is stamped onto the PDF, not the page
    preview = render_html(sample(b), "question_paper", katex_base="/static/katex")
    assert "DRAFT" in preview and "brand-header" in preview and "brand-footer" in preview
    plain = render_html(sample(None), "question_paper")
    assert "<div class=\"bm " not in plain and "<div class=\"brand-band" not in plain


def _docx_parts(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        read = lambda prefix: "".join(z.read(n).decode() for n in names if n.startswith(prefix))  # noqa: E731
        return read("word/document.xml"), read("word/header"), read("word/footer")


def test_docx_branding(tmp_path):
    b = make_brand("split_band", watermark=Watermark(kind="text", text="DRAFT"))
    write_docx(sample(b), "question_paper", tmp_path / "q.docx")
    doc, head, foot = _docx_parts(tmp_path / "q.docx")
    assert "Vidya Institute" in head and "Question Paper" in head
    assert 'behindDoc="1"' in head
    assert 'w:instr="PAGE"' in foot and "Confidential" in foot
    assert 'w:num="2"' in doc  # the two-column body survives


def test_docx_masthead_and_unbranded_footer(tmp_path):
    write_docx(sample(make_brand("letterhead_right")), "answer_key", tmp_path / "a.docx")
    doc, _, _ = _docx_parts(tmp_path / "a.docx")
    assert doc.index("Vidya Institute") < doc.index("Practice Set 4")  # masthead before the title
    assert "<w:tbl>" in doc
    write_docx(sample(None), "question_paper", tmp_path / "p.docx")
    doc, head, foot = _docx_parts(tmp_path / "p.docx")
    assert "Practice Set 4" in foot and 'w:instr="NUMPAGES"' in foot
    assert "behindDoc" not in head


def test_render_all_with_brand_prints_on_every_page(tmp_path):
    import pymupdf

    from app.render import render_all

    b = make_brand("classic_center", watermark=Watermark(kind="text", text="WATERMARKED"))
    res = asyncio.run(render_all(sample(b), tmp_path))
    assert all(v == 0 for v in res["katex_errors"].values())
    doc = pymupdf.open(tmp_path / "question_paper.pdf")
    assert len(doc) >= 2
    for page in doc:
        text = page.get_text()
        assert "Vidya Institute" in text and "WATERMARKED" in text


def test_store_brand_round_trip(tmp_path):
    store = Store(tmp_path / "b.db")
    b = make_brand(id="abc")
    store.save_brand(b)
    assert store.get_brand("abc") == b
    assert [x.id for x in store.list_brands()] == ["abc"]
    assert store.delete_brand("abc") and store.get_brand("abc") is None
    assert not store.delete_brand("abc")


def test_second_line_slots():
    b = make_brand("split_band", header=Band(left="logo_institute_tagline", center="tagline", right="institute_tagline"))
    ctx = branding.make_ctx(sample(b), "Question Paper")
    head, _, margins = branding.pdf_layout(b, ctx)
    assert head.count("Mock series 2027") == 3 and head.count("Vidya Institute") == 2 and "<img" in head
    assert margins["top"] == "21mm"  # logo slot makes the band taller
    no_tag = make_brand(tagline="")
    assert branding.slot_html("tagline", no_tag, b.header, ctx, True) == ""
    assert "&middot;" not in branding.slot_html("institute_tagline", no_tag, b.header, ctx, True)

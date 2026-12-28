"""Regression tests for layout-aware PDF parsing, IRB chunking, and OCR fallback."""

from __future__ import annotations

import types

import app.services.pdf_parser as pdf_parser


def test_reflow_dehyphenates_words_and_preserves_citations():
    lines = [
        "These regulations provide guidance with respect to the",
        "automatic enrollment require\u2011",
        "ments that apply to certain retire\u2011",
        "ment plans. See \u00a7 1.414A\u2011",
        "1(c)(3)(ii)",
        "(A) for details on pre\u2011",
        "enactment plans.",
    ]
    out = pdf_parser._reflow_column_lines(lines)
    assert "requirements" in out
    assert "retirement" in out
    assert "pre-enactment" in out
    assert "§ 1.414A-1(c)(3)(ii)(A)" in out


def test_extract_footer_metadata():
    is_footer, meta = pdf_parser._extract_footer_metadata("Bulletin No. 2026\u201351 1265 December 14, 2026")
    assert is_footer is True
    assert meta == {
        "bulletin_no": "2026-51",
        "irb_page": "1265",
        "bulletin_date": "December 14, 2026",
    }

    is_footer2, meta2 = pdf_parser._extract_footer_metadata("December 14, 2026 1292 Bulletin No. 2026\u201351")
    assert is_footer2 is True
    assert meta2["irb_page"] == "1292"
    assert meta2["bulletin_no"] == "2026-51"


def test_table_to_markdown():
    rows = [["Qualified State", "Amount Allocated"], ["California", "1,170,974"], ["Texas", "943,491"]]
    md = pdf_parser._table_to_markdown(rows)
    assert "| Qualified State | Amount Allocated |" in md
    assert "| --- | --- |" in md
    assert "| California | 1,170,974 |" in md


def test_column_ordering_left_to_right():
    # Two narrow columns (left x=50..250, right x=320..520) on a 600pt page.
    blocks = [
        (320, 100, 520, 140, "RIGHT-TOP", 9.5),
        (50, 120, 250, 160, "LEFT-MID", 9.5),
        (50, 80, 250, 110, "LEFT-TOP", 9.5),
        (320, 160, 520, 200, "RIGHT-MID", 9.5),
    ]
    ordered = pdf_parser._cluster_columns_and_order(blocks, page_width=600.0)
    assert ordered == ["LEFT-TOP", "LEFT-MID", "RIGHT-TOP", "RIGHT-MID"]


def test_parse_law_pdf_hierarchy_and_cross_item_isolation():
    pages = [
        pdf_parser.PageData(
            pdf_page=1,
            bulletin_no="2026-51",
            bulletin_date="December 14, 2026",
            text="HIGHLIGHTS OF THIS ISSUE\n\nNotice 2026-72, page 1285.\n\nSynopsis only.",
        ),
        pdf_parser.PageData(
            pdf_page=32,
            irb_page="1292",
            bulletin_no="2026-51",
            bulletin_date="December 14, 2026",
            text=(
                "Part III\n\n"
                "Notice 2026-72\n\n"
                "SECTION 5. REQUEST FOR COMMENTS\n\n"
                "Deadline is February 12, 2027.\n\n"
                "Rev. Proc. 2026-38\n\n"
                "SECTION 1. PURPOSE\n\n"
                "Unused housing credit carryovers."
            ),
        ),
    ]
    orig = pdf_parser.extract_pdf_pages
    pdf_parser.extract_pdf_pages = lambda _raw: pages
    try:
        chunks, md = pdf_parser.parse_law_pdf(b"", "irb26-51.pdf")
    finally:
        pdf_parser.extract_pdf_pages = orig

    assert len(chunks) >= 3
    highlights = [c for c in chunks if c.authority_type == "highlights"]
    assert highlights and all(c.is_authoritative is False for c in highlights)

    rev_proc_chunks = [c for c in chunks if c.item_id == "Rev. Proc. 2026-38"]
    assert rev_proc_chunks
    assert rev_proc_chunks[0].is_authoritative is True
    assert all("February 12, 2027" not in c.clean_text for c in rev_proc_chunks)
    assert "Rev. Proc. 2026-38" in md


def test_ocr_fallback_triggers_on_scanned_page():
    class _FakePage:
        def extract_text(self):
            return ""

    class _FakeReader:
        def __init__(self, _bio):
            self.pages = [_FakePage()]

    orig_reader = pdf_parser.PdfReader
    orig_ocr = pdf_parser._ocr_pdf_page_pdf2image
    pdf_parser.PdfReader = _FakeReader
    pdf_parser._ocr_pdf_page_pdf2image = lambda _raw, _pnum, dpi=250: "Scanned Notice 2026-72 text recovered."
    try:
        pages = pdf_parser._extract_pages_with_pypdf(b"%PDF-fake", enable_ocr=True)
    finally:
        pdf_parser.PdfReader = orig_reader
        pdf_parser._ocr_pdf_page_pdf2image = orig_ocr

    assert len(pages) == 1
    assert pages[0].ocr_used is True
    assert pages[0].ocr_engine == "pdf2image+tesseract"
    assert "Notice 2026-72" in pages[0].text


def test_ocr_status_shape():
    status = pdf_parser.ocr_status()
    assert isinstance(status, dict)
    for key in ("available", "engine", "pytesseract_installed", "pillow_installed", "tesseract_binary", "pdf_renderer"):
        assert key in status

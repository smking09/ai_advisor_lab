"""Layout-aware, structure-preserving parser and cleaner for IRS & legal PDFs.

Uses PyMuPDF (`fitz`) when installed for multi-column bounding-box ordering,
table extraction, and footnote separation, with a coordinate-aware `pypdf`
fallback. Produces cleanly phrased paragraphs and hierarchical legal chunks
with exact page and section citations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover - optional at import time
    try:
        import fitz  # fallback for older PyMuPDF releases
    except ImportError:
        fitz = None

try:
    import pytesseract
except ImportError:  # pragma: no cover - optional OCR dependency
    pytesseract = None

try:
    from PIL import Image
except ImportError:  # pragma: no cover - optional OCR dependency
    Image = None

try:
    from pdf2image import convert_from_bytes
except ImportError:  # pragma: no cover - optional OCR fallback dependency
    convert_from_bytes = None

from pypdf import PdfReader


# Prefixes that legitimately keep a hyphen across a line break.
KEEP_HYPHEN_PREFIXES = (
    "pre", "post", "non", "anti", "multi", "self", "cross", "sub", "semi",
    "inter", "intra", "co", "re", "ex", "de", "tax", "employer", "employee",
    "participant", "salary", "cash", "long", "short", "part", "full", "well",
    "two", "one", "three", "four", "five", "ten", "first", "second", "third",
    "good", "arm", "year", "per", "after", "before", "on", "off", "in",
    "out", "by", "up", "to", "time", "fact", "law", "rule", "safe", "low",
    "high", "cost", "fee", "no", "zero", "auto", "over", "under", "half",
    "nonacquiescence", "carry", "spin", "opt", "take", "break", "dining",
    "food", "eating", "third", "fair", "headcount", "based", "related",
    "directed", "favored", "enrolled", "qualified", "operated", "contributed",
)

# Running footer / header patterns on IRS Internal Revenue Bulletins.
FOOTER_RE_1 = re.compile(
    r"^\s*Bulletin\s+No\.\s*(\d{4}[–\-]\d+)\s+([ivxlcdm]+|\d+)\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})\s*$",
    re.I,
)
FOOTER_RE_2 = re.compile(
    r"^\s*([A-Z][a-z]+\s+\d{1,2},\s+\d{4})\s+([ivxlcdm]+|\d+)\s+Bulletin\s+No\.\s*(\d{4}[–\-]\d+)\s*$",
    re.I,
)
BULLETIN_META_RE = re.compile(r"Bulletin\s+No\.\s*(\d{4}[–\-]\d+)", re.I)
DATE_META_RE = re.compile(
    r"\b((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4})\b"
)

# Structural heading patterns inside IRS Bulletins and legal PDFs.
PART_RE = re.compile(r"^Part\s+(I|II|III|IV)\b(?:\s*[—\-–.]\s*(.*))?$", re.I)
ITEM_PATTERNS: list[tuple[str, re.Pattern[str], bool]] = [
    ("treasury_decision", re.compile(r"^(T\.D\.\s*\d+)\b"), True),
    ("notice", re.compile(r"^(Notice\s+\d{4}[–\-]\d+)\b"), True),
    ("rev_proc", re.compile(r"^(Rev\.\s*Proc\.\s*\d{4}[–\-]\d+)\b"), True),
    ("rev_rul", re.compile(r"^(Rev\.\s*Rul\.\s*\d{4}[–\-]\d+)\b"), True),
    ("announcement", re.compile(r"^(Announcement\s+\d{4}[–\-]\d+)\b"), True),
    ("proposed_reg", re.compile(r"^(REG[–\-]\d+[–\-]\d+)\b"), False),
    ("aod", re.compile(r"^(AOD\s+\d{4}[–\-]\d+)\b"), True),
]

SPECIAL_DOC_SECTIONS = {
    "HIGHLIGHTS OF THIS ISSUE": ("highlights", False),
    "HIGHLIGHTS": ("highlights", False),
    "THE IRS MISSION": ("front_matter", False),
    "INTRODUCTION": ("front_matter", True),
    "DEFINITION OF TERMS": ("reference", True),
    "ABBREVIATIONS": ("reference", True),
    "NUMERICAL FINDING LIST": ("finding_list", False),
    "FINDING LIST OF CURRENT ACTIONS ON": ("finding_list", False),
}

MAJOR_HEADING_RE = re.compile(
    r"^(?:"
    r"SECTION\s+\d+\.\s+[A-Z0-9 ,\-–—()/]+|"
    r"Section\s+\d+\.\s+[A-Z].+|"
    r"§\s*\d+(?:\.\d+[A-Za-z0-9()\-]*)?\s+[A-Z].+|"
    r"Par\.\s*\d+\.|"
    r"PART\s+\d+[—\-–].+|"
    r"(?:SUMMARY|DATES|FOR FURTHER INFORMATION CONTACT|SUPPLEMENTARY INFORMATION|BACKGROUND|"
    r"AUTHORITY|EFFECTIVE DATE|APPLICABILITY DATE|DRAFTING INFORMATION|LIST OF SUBJECTS|"
    r"ADOPTION OF AMENDMENTS TO THE REGULATIONS|USER FEE EFFECTIVE IN \d{4}|"
    r"REQUEST FOR COMMENTS|RELIANCE)\s*:?$|"
    r"[IVXLCDM]+\.\s+[A-Z].+|"
    r"[A-Z]\.\s+[A-Z][a-z].+|"
    r"ARTICLE\s+[IVXLCDM\d]+.*|"
    r"CHAPTER\s+\d+.*"
    r")$"
)

SUBSECTION_START_RE = re.compile(
    r"^(?:"
    r"\.\d{2}\s+.+|"
    r"\([a-z]\)\s+[A-Z].+|"
    r"\(\d+\)\s+[A-Z].+|"
    r"\([A-Z]\)\s+[A-Z].+|"
    r"\([ivx]+\)\s+[A-Z].+|"
    r"\d+\.\s+[A-Z].+"
    r")"
)


@dataclass
class PageData:
    pdf_page: int
    irb_page: str | None = None
    bulletin_no: str | None = None
    bulletin_date: str | None = None
    text: str = ""
    footnotes: list[str] = field(default_factory=list)
    ocr_used: bool = False
    ocr_engine: str | None = None


@dataclass
class StructuredChunk:
    chunk_index: int
    content: str
    clean_text: str
    pdf_page: int
    irb_page: str | None
    bulletin_no: str | None
    part: str | None
    item_id: str | None
    authority_type: str
    is_authoritative: bool
    section_path: str
    citation: str
    metadata: dict[str, Any] = field(default_factory=dict)


def _normalize_hyphens_and_spaces(text: str) -> str:
    """Fix PDF line-wrap hyphens while keeping legitimate compound/citation hyphens."""
    # Replace soft hyphen U+00AD unconditionally when breaking lines.
    text = text.replace("\u00ad\n", "").replace("\u00ad", "")

    def _join_hyphen_break(match: re.Match[str]) -> str:
        left = match.group(1)
        hyph = match.group(2)
        right = match.group(3)
        # Keep hyphen for citations like §1.414A-\n1 or 401(k)-\n1 or all-caps/digits.
        if re.search(r"[\d§()]$", left) or re.match(r"^[\d(]", right):
            return f"{left}-{right}"
        if left.lower() in KEEP_HYPHEN_PREFIXES:
            return f"{left}-{right}"
        # Keep hyphen if right starts uppercase (e.g. SECURE-\n2.0 or Pre-\nEnactment).
        if right and right[0].isupper():
            return f"{left}-{right}"
        return f"{left}{right}"

    # Match word fragment + hyphen/non-breaking hyphen + newline + optional spaces + continuation.
    text = re.sub(
        r"([A-Za-z0-9§()]+)([-\u2011])\s*\n\s*([A-Za-z0-9(]+)",
        _join_hyphen_break,
        text,
    )
    # Normalize remaining non-breaking hyphens to standard ASCII hyphens for clean search.
    text = text.replace("\u2011", "-")
    # Normalize unicode spaces (NBSP, thin space).
    text = text.replace("\u00a0", " ").replace("\u2009", " ")
    return text


def _looks_like_heading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 160:
        return False
    upper = s.upper()
    if upper in SPECIAL_DOC_SECTIONS:
        return True
    if PART_RE.match(s):
        return True
    if any(p.match(s) for _, p, _ in ITEM_PATTERNS):
        return True
    if MAJOR_HEADING_RE.match(s):
        return True
    return False


def _looks_like_list_or_subsection_start(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if SUBSECTION_START_RE.match(s):
        return True
    if re.match(r"^[•\-*]\s+", s):
        return True
    return False


def _reflow_column_lines(lines: list[str]) -> str:
    """Reflow raw lines from a single column or block into cleanly phrased paragraphs."""
    cleaned_lines = [ln.rstrip() for ln in lines if ln.strip()]
    if not cleaned_lines:
        return ""

    paragraphs: list[str] = []
    buf: list[str] = []

    def flush():
        if buf:
            joined = _normalize_hyphens_and_spaces("\n".join(buf))
            joined = re.sub(r"\s*\n\s*", " ", joined)
            joined = re.sub(r"[ \t]+", " ", joined).strip()
            if joined:
                paragraphs.append(joined)
            buf.clear()

    for ln in cleaned_lines:
        s = ln.strip()
        # Preserve Markdown tables verbatim.
        if s.startswith("|") and s.endswith("|"):
            flush()
            paragraphs.append(s)
            continue

        if _looks_like_heading(s):
            flush()
            paragraphs.append(_normalize_hyphens_and_spaces(s))
            continue

        if _looks_like_list_or_subsection_start(s) and buf:
            flush()

        buf.append(s)

    flush()
    out = _normalize_hyphens_and_spaces("\n\n".join(paragraphs))
    # Fix split citations like "section 401(k) (2)" -> "section 401(k)(2)" and "§ 1.414A- 1" -> "§ 1.414A-1".
    out = re.sub(r"(§\s*\d+(?:\.\d+[A-Za-z0-9()\-]*)?)\s+(?=\([a-zA-Z0-9]+\))", r"\1", out)
    out = re.sub(r"(\(\d+\)|\(\w\))\s+(?=\([a-zA-Z0-9]+\))", r"\1", out)
    out = re.sub(r"([a-zA-Z0-9])-\s+([a-zA-Z0-9])", r"\1-\2", out)
    return out


def _extract_footer_metadata(line: str) -> tuple[bool, dict[str, str | None]]:
    """Detect and parse IRS Bulletin running headers/footers."""
    s = line.strip()
    m1 = FOOTER_RE_1.match(s)
    if m1:
        return True, {
            "bulletin_no": m1.group(1).replace("–", "-"),
            "irb_page": m1.group(2),
            "bulletin_date": m1.group(3),
        }
    m2 = FOOTER_RE_2.match(s)
    if m2:
        return True, {
            "bulletin_date": m2.group(1),
            "irb_page": m2.group(2),
            "bulletin_no": m2.group(3).replace("–", "-"),
        }
    if re.match(r"^(?:Page\s+)?\d+\s*(?:of\s*\d+)?$", s, re.I):
        return True, {}
    return False, {}


def _table_to_markdown(rows: list[list[str | None]]) -> str:
    """Convert extracted PDF table rows into a clean Markdown table."""
    cleaned: list[list[str]] = []
    for row in rows:
        cells = [
            _normalize_hyphens_and_spaces(" ".join((c or "").split())).replace("|", "\\|")
            for c in row
        ]
        if any(cells):
            cleaned.append(cells)
    if not cleaned:
        return ""
    width = max(len(r) for r in cleaned)
    norm = [r + [""] * (width - len(r)) for r in cleaned]
    header = "| " + " | ".join(norm[0]) + " |"
    sep = "| " + " | ".join("---" for _ in range(width)) + " |"
    body = ["| " + " | ".join(r) + " |" for r in norm[1:]]
    return "\n".join([header, sep, *body])


def _cluster_columns_and_order(
    blocks: list[tuple[float, float, float, float, str, float]],
    page_width: float,
) -> list[str]:
    """Order text blocks into reading order across 1-, 2-, or 3-column bands.

    Each block tuple is (x0, y0, x1, y1, text, avg_font_size).
    Full-width blocks (spanning > 55% of page width) act as horizontal band
    dividers; blocks between dividers are sorted column-first (left -> mid -> right)
    and top-to-bottom within each column.
    """
    if not blocks:
        return []

    # Sort top-to-bottom first to identify full-width dividers (e.g. tables, banners).
    blocks_y = sorted(blocks, key=lambda b: (round(b[1], 1), b[0]))

    def col_bucket(x0: float, x1: float) -> int:
        cx = (x0 + x1) / 2.0
        # Detect whether page uses 2-col or 3-col geometry based on narrow blocks.
        narrow_xs = [(b[0] + b[2]) / 2.0 for b in blocks if (b[2] - b[0]) < page_width * 0.52]
        has_center_col = any(page_width * 0.36 <= x <= page_width * 0.64 for x in narrow_xs)
        if has_center_col:
            if cx < page_width * 0.36:
                return 0
            if cx < page_width * 0.66:
                return 1
            return 2
        return 0 if cx < page_width * 0.5 else 1

    ordered_texts: list[str] = []
    band: list[tuple[float, float, float, float, str, float]] = []

    def flush_band():
        if not band:
            return
        band_sorted = sorted(band, key=lambda b: (col_bucket(b[0], b[2]), round(b[1], 1), b[0]))
        for b in band_sorted:
            ordered_texts.append(b[4])
        band.clear()

    for b in blocks_y:
        bw = b[2] - b[0]
        if bw >= page_width * 0.56:
            flush_band()
            ordered_texts.append(b[4])
        else:
            band.append(b)
    flush_band()
    return ordered_texts


def ocr_status() -> dict[str, Any]:
    """Report whether optional Tesseract OCR dependencies are available."""
    import shutil

    tesseract_bin = shutil.which("tesseract") is not None
    can_render = (fitz is not None) or (convert_from_bytes is not None)
    ready = bool(pytesseract is not None and Image is not None and tesseract_bin and can_render)
    engine = None
    if ready:
        engine = "pymupdf+tesseract" if fitz is not None else "pdf2image+tesseract"
    return {
        "available": ready,
        "engine": engine,
        "pytesseract_installed": pytesseract is not None,
        "pillow_installed": Image is not None,
        "tesseract_binary": tesseract_bin,
        "pdf_renderer": "pymupdf" if fitz is not None else ("pdf2image" if convert_from_bytes is not None else None),
    }


def _ocr_single_pymupdf_page(page, dpi: int = 250) -> str:
    """Rasterize a single PyMuPDF page and extract text via Tesseract OCR."""
    if pytesseract is None or Image is None:
        return ""
    try:
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        img = Image.open(BytesIO(pix.tobytes("png")))
        raw_ocr = pytesseract.image_to_string(img) or ""
        return _reflow_column_lines([ln for ln in raw_ocr.splitlines() if ln.strip()])
    except Exception:
        return ""


def _ocr_pdf_page_pdf2image(raw: bytes, page_num: int, dpi: int = 250) -> str:
    """Rasterize one PDF page via pdf2image (Poppler) and extract text via Tesseract OCR."""
    if pytesseract is None or convert_from_bytes is None:
        return ""
    try:
        imgs = convert_from_bytes(raw, dpi=dpi, first_page=page_num, last_page=page_num)
        if not imgs:
            return ""
        raw_ocr = pytesseract.image_to_string(imgs[0]) or ""
        return _reflow_column_lines([ln for ln in raw_ocr.splitlines() if ln.strip()])
    except Exception:
        return ""


def _extract_pages_with_pymupdf(raw: bytes, enable_ocr: bool = True) -> list[PageData]:
    """Extract column-ordered text, tables, footnotes, and footer metadata via PyMuPDF."""
    doc = fitz.open(stream=raw, filetype="pdf")
    pages: list[PageData] = []
    last_bulletin_no: str | None = None
    last_bulletin_date: str | None = None

    for idx, page in enumerate(doc, start=1):
        pw = float(page.rect.width)
        ph = float(page.rect.height)
        pdata = PageData(pdf_page=idx)

        # 1. Extract tables if PyMuPDF supports find_tables().
        table_rects: list[tuple[float, float, float, float]] = []
        table_blocks: list[tuple[float, float, float, float, str, float]] = []
        if hasattr(page, "find_tables"):
            try:
                tf = page.find_tables()
                for tbl in tf.tables:
                    rows = tbl.extract()
                    md = _table_to_markdown(rows)
                    if md:
                        x0, y0, x1, y1 = tbl.bbox
                        table_rects.append((x0, y0, x1, y1))
                        table_blocks.append((x0, y0, x1, y1, md, 9.0))
            except Exception:
                pass

        def _inside_table(x0: float, y0: float, x1: float, y1: float) -> bool:
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            for tx0, ty0, tx1, ty1 in table_rects:
                if tx0 - 2 <= cx <= tx1 + 2 and ty0 - 2 <= cy <= ty1 + 2:
                    return True
            return False

        # 2. Extract text blocks with font sizes via dict mode.
        d = page.get_text("dict")
        body_blocks: list[tuple[float, float, float, float, str, float]] = []
        footnote_blocks: list[tuple[float, float, float, float, str, float]] = []

        for b in d.get("blocks", []):
            if b.get("type") != 0:
                continue
            bx0, by0, bx1, by1 = b["bbox"]
            if _inside_table(bx0, by0, bx1, by1):
                continue

            lines_txt: list[str] = []
            font_sizes: list[float] = []
            for ln in b.get("lines", []):
                spans = ln.get("spans", [])
                line_str = "".join(sp.get("text", "") for sp in spans).strip()
                if line_str:
                    lines_txt.append(line_str)
                    for sp in spans:
                        if sp.get("text", "").strip():
                            font_sizes.append(float(sp.get("size", 9.5)))
            if not lines_txt:
                continue

            avg_size = sum(font_sizes) / len(font_sizes) if font_sizes else 9.5
            block_text = "\n".join(lines_txt)

            # Check running footer/header at very top or bottom margin.
            if by0 > ph * 0.90 or by1 < ph * 0.08:
                is_footer, meta = _extract_footer_metadata(block_text.replace("\n", " "))
                if is_footer:
                    if meta.get("bulletin_no"):
                        pdata.bulletin_no = meta["bulletin_no"]
                        last_bulletin_no = meta["bulletin_no"]
                    if meta.get("bulletin_date"):
                        pdata.bulletin_date = meta["bulletin_date"]
                        last_bulletin_date = meta["bulletin_date"]
                    if meta.get("irb_page"):
                        pdata.irb_page = meta["irb_page"]
                    continue

            # Capture bulletin metadata on page 1 top right.
            if idx == 1:
                m_bno = BULLETIN_META_RE.search(block_text)
                if m_bno:
                    pdata.bulletin_no = m_bno.group(1).replace("–", "-")
                    last_bulletin_no = pdata.bulletin_no
                m_dt = DATE_META_RE.search(block_text)
                if m_dt:
                    pdata.bulletin_date = m_dt.group(1)
                    last_bulletin_date = pdata.bulletin_date

            # Footnotes sit in bottom 25% with smaller font size (<= 8.0pt).
            if by0 > ph * 0.72 and avg_size <= 8.2 and not _looks_like_heading(lines_txt[0]):
                footnote_blocks.append((bx0, by0, bx1, by1, _reflow_column_lines(lines_txt), avg_size))
                continue

            body_blocks.append((bx0, by0, bx1, by1, _reflow_column_lines(lines_txt), avg_size))

        if not pdata.bulletin_no:
            pdata.bulletin_no = last_bulletin_no
        if not pdata.bulletin_date:
            pdata.bulletin_date = last_bulletin_date

        all_body = body_blocks + table_blocks
        ordered = _cluster_columns_and_order(all_body, pw)
        pdata.text = "\n\n".join(t for t in ordered if t)

        # OCR fallback for scanned / image-only pages with virtually no selectable text.
        if enable_ocr and len(pdata.text.strip()) < 25:
            ocr_txt = _ocr_single_pymupdf_page(page)
            if ocr_txt.strip():
                pdata.text = ocr_txt
                pdata.ocr_used = True
                pdata.ocr_engine = "pymupdf+tesseract"

        if footnote_blocks:
            footnote_blocks.sort(key=lambda b: (round(b[1], 1), b[0]))
            pdata.footnotes = [fb[4] for fb in footnote_blocks if fb[4]]

        pages.append(pdata)

    return pages


def _extract_pages_with_pypdf(raw: bytes, enable_ocr: bool = True) -> list[PageData]:
    """Fallback extractor using pypdf when PyMuPDF is unavailable."""
    reader = PdfReader(BytesIO(raw))
    pages: list[PageData] = []
    last_bulletin_no: str | None = None
    last_bulletin_date: str | None = None

    for idx, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        pdata = PageData(pdf_page=idx)
        kept_lines: list[str] = []

        for line in raw_text.splitlines():
            s = line.strip()
            if not s:
                continue
            is_footer, meta = _extract_footer_metadata(s)
            if is_footer:
                if meta.get("bulletin_no"):
                    pdata.bulletin_no = meta["bulletin_no"]
                    last_bulletin_no = meta["bulletin_no"]
                if meta.get("bulletin_date"):
                    pdata.bulletin_date = meta["bulletin_date"]
                    last_bulletin_date = meta["bulletin_date"]
                if meta.get("irb_page"):
                    pdata.irb_page = meta["irb_page"]
                continue

            if idx == 1:
                m_bno = BULLETIN_META_RE.search(s)
                if m_bno:
                    pdata.bulletin_no = m_bno.group(1).replace("–", "-")
                    last_bulletin_no = pdata.bulletin_no
                m_dt = DATE_META_RE.search(s)
                if m_dt:
                    pdata.bulletin_date = m_dt.group(1)
                    last_bulletin_date = pdata.bulletin_date

            kept_lines.append(s)

        if not pdata.bulletin_no:
            pdata.bulletin_no = last_bulletin_no
        if not pdata.bulletin_date:
            pdata.bulletin_date = last_bulletin_date

        pdata.text = _reflow_column_lines(kept_lines)
        if enable_ocr and len(pdata.text.strip()) < 25:
            ocr_txt = _ocr_pdf_page_pdf2image(raw, idx)
            if ocr_txt.strip():
                pdata.text = ocr_txt
                pdata.ocr_used = True
                pdata.ocr_engine = "pdf2image+tesseract"
        pages.append(pdata)

    return pages


def extract_pdf_pages(raw: bytes, enable_ocr: bool = True) -> list[PageData]:
    """Extract cleanly phrased per-page text and metadata from a PDF (with OCR fallback)."""
    if fitz is not None:
        return _extract_pages_with_pymupdf(raw, enable_ocr=enable_ocr)
    return _extract_pages_with_pypdf(raw, enable_ocr=enable_ocr)


def _split_oversized_paragraph(text: str, max_chars: int = 1200) -> list[str]:
    """Split long paragraphs on sentence boundaries rather than mid-word."""
    if len(text) <= max_chars:
        return [text]
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z§(])", text)
    parts: list[str] = []
    cur = ""
    for sent in sentences:
        if len(cur) + len(sent) + 1 <= max_chars:
            cur = f"{cur} {sent}".strip()
        else:
            if cur:
                parts.append(cur)
            if len(sent) <= max_chars:
                cur = sent
            else:
                # Hard wrap only if a single sentence exceeds max_chars.
                for i in range(0, len(sent), max_chars):
                    parts.append(sent[i : i + max_chars].strip())
                cur = ""
    if cur:
        parts.append(cur)
    return parts


def _build_citation(
    filename: str,
    bulletin_no: str | None,
    item_id: str | None,
    subsection: str | None,
    irb_page: str | None,
    pdf_page: int,
) -> str:
    """Build a canonical human-verifiable legal citation string."""
    parts: list[str] = []
    if item_id:
        parts.append(item_id)
    else:
        parts.append(filename)
    if subsection:
        parts.append(subsection)
    if bulletin_no:
        if irb_page:
            parts.append(f"{bulletin_no} I.R.B. {irb_page}")
        else:
            parts.append(f"Bulletin {bulletin_no}")
    elif irb_page:
        parts.append(f"p. {irb_page}")
    parts.append(f"PDF p. {pdf_page}")
    return ", ".join(parts)


def parse_law_pdf(
    raw: bytes,
    filename: str,
    max_chunk_chars: int = 1200,
) -> tuple[list[StructuredChunk], str]:
    """Parse a legal/IRS PDF into cleanly phrased, citation-grounded chunks and Markdown.

    Returns (chunks, full_clean_markdown).
    """
    pages = extract_pdf_pages(raw)

    # Track live hierarchical document state across pages.
    current_part: str | None = None
    current_item: str | None = None
    current_auth_type: str = "legal_document"
    current_authoritative: bool = True
    current_section: str | None = None
    current_subsection: str | None = None

    chunks: list[StructuredChunk] = []
    md_sections: list[str] = []

    def make_path() -> str:
        nodes = [x for x in (current_part, current_item, current_section, current_subsection) if x]
        return " > ".join(nodes) if nodes else filename

    def add_chunk(text: str, page: PageData) -> None:
        nonlocal chunks
        sub_label = current_subsection or current_section
        citation = _build_citation(
            filename=filename,
            bulletin_no=page.bulletin_no,
            item_id=current_item,
            subsection=sub_label,
            irb_page=page.irb_page,
            pdf_page=page.pdf_page,
        )
        sec_path = make_path()
        header = f"[Citation: {citation} | Path: {sec_path} | Authoritative: {'Yes' if current_authoritative else 'No (Synopsis/Proposed/Index)'}]"
        for piece in _split_oversized_paragraph(text, max_chars=max_chunk_chars):
            idx = len(chunks)
            chunks.append(
                StructuredChunk(
                    chunk_index=idx,
                    content=f"{header}\n{piece}",
                    clean_text=piece,
                    pdf_page=page.pdf_page,
                    irb_page=page.irb_page,
                    bulletin_no=page.bulletin_no,
                    part=current_part,
                    item_id=current_item,
                    authority_type=current_auth_type,
                    is_authoritative=current_authoritative,
                    section_path=sec_path,
                    citation=citation,
                    metadata={
                        "bulletin_date": page.bulletin_date,
                        "authority_type": current_auth_type,
                        "is_authoritative": current_authoritative,
                        "part": current_part,
                        "ocr_used": page.ocr_used,
                        "ocr_engine": page.ocr_engine,
                    },
                )
            )

    for page in pages:
        paragraphs = [p.strip() for p in page.text.split("\n\n") if p.strip()]
        buf: list[str] = []
        md_sections.append(
            f"\n---\n### PDF Page {page.pdf_page}"
            + (f" (IRB p. {page.irb_page})" if page.irb_page else "")
        )

        def flush_buf() -> None:
            if buf:
                combined = "\n\n".join(buf)
                add_chunk(combined, page)
                buf.clear()

        for para in paragraphs:
            first_line = para.splitlines()[0].strip()
            upper = first_line.upper()

            # Check special front/back matter sections (reset item context).
            matched_special = False
            for key, (atype, is_auth) in SPECIAL_DOC_SECTIONS.items():
                if upper.startswith(key):
                    flush_buf()
                    current_item = first_line
                    current_auth_type = atype
                    current_authoritative = is_auth
                    current_section = None
                    current_subsection = None
                    md_sections.append(f"\n## {first_line}")
                    matched_special = True
                    break
            if matched_special:
                continue

            # Check Part I / II / III / IV boundary.
            m_part = PART_RE.match(first_line)
            if m_part:
                flush_buf()
                current_part = f"Part {m_part.group(1).upper()}"
                current_section = None
                current_subsection = None
                md_sections.append(f"\n# {first_line}")
                continue

            # Check Item header (T.D. 10061, Notice 2026-72, Rev. Proc. 2026-38, etc.).
            # Avoid switching item when Highlights page merely lists them with ", page 1294".
            if current_auth_type != "highlights" or not re.search(r",\s*page\s+\d+", first_line, re.I):
                matched_item = False
                for atype, pat, is_auth in ITEM_PATTERNS:
                    m_item = pat.match(first_line)
                    if m_item:
                        flush_buf()
                        current_item = m_item.group(1)
                        current_auth_type = atype
                        current_authoritative = is_auth
                        current_section = None
                        current_subsection = None
                        md_sections.append(f"\n## {first_line}")
                        matched_item = True
                        break
                if matched_item:
                    if len(para) > len(first_line):
                        buf.append(para)
                        md_sections.append(para)
                    continue

            # Check major section headings (SECTION 1. PURPOSE, §1.414A-1, I. Section ...).
            if _looks_like_heading(first_line) and not any(p.match(first_line) for _, p, _ in ITEM_PATTERNS):
                flush_buf()
                if re.match(r"^(?:SECTION|§|PART\s+\d+|ARTICLE|CHAPTER|SUMMARY|DATES|Background|Authority)", first_line, re.I):
                    current_section = first_line[:120]
                    current_subsection = None
                else:
                    current_subsection = first_line[:120]
                md_sections.append(f"\n### {first_line}")
                if len(para) > len(first_line):
                    buf.append(para)
                    md_sections.append(para)
                continue

            # Check numbered subsection (.01, (a), (1)) to start a clean boundary if buffer is non-trivial.
            m_sub = re.match(r"^(\.\d{2}|\([a-z0-9]+\))\s+", first_line)
            if m_sub:
                if sum(len(x) for x in buf) >= 450:
                    flush_buf()
                current_subsection = m_sub.group(1)

            md_sections.append(para)

            # Group consecutive paragraphs up to max_chunk_chars.
            if sum(len(x) for x in buf) + len(para) + 2 > max_chunk_chars and buf:
                flush_buf()
            buf.append(para)

        flush_buf()

        if page.footnotes:
            fn_text = "\n".join(page.footnotes)
            current_subsection = "Footnotes"
            add_chunk(fn_text, page)
            md_sections.append(f"\n**Footnotes (PDF p. {page.pdf_page}):**\n{fn_text}")
            current_subsection = None

    return chunks, "\n\n".join(md_sections).strip()

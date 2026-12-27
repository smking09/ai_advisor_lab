"""7-step Knowledge & RAG Pipeline for Wyoming LLC Formation + IRS EIN/Taxation.

Steps covered:
  1. Collect official Wyoming LLC formation documents (sos.wyo.gov / local PDFs).
  2. Collect official IRS EIN & LLC taxation documents (irs.gov PDFs/pages).
  3. Generate 10-20 structured knowledge documents using GPT (OpenAI) or Ollama.
  4. Generate realistic synthetic customer questions and edge-case scenarios.
  5. Save generated documents and test scenarios in JSONL format.
  6. Chunk documents and store embeddings in PostgreSQL + pgvector.
  7. Evaluate the RAG system against real & synthetic customer questions.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
import requests

from app import db
from app.config import cfg
from app.db import db_init, pool
from app.services.ollama import embed_batch, ollama_chat
from app.services.pdf_parser import extract_pdf_pages
from app.services.rag import retrieve, to_pgvector_literal

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; AIAdvisorsLab/1.0; +https://localhost)",
    "Accept": "text/html,application/pdf,*/*;q=0.8",
}

OFFICIAL_SOURCES: list[dict[str, str]] = [
    {
        "source_id": "wy_sos_start",
        "jurisdiction": "Wyoming",
        "title": "Wyoming Secretary of State - Start a Business & LLC Formation",
        "url": "https://sos.wyo.gov/Business/StartABusiness.aspx",
        "fallback_summary": (
            "Wyoming LLC Formation (Wyoming Secretary of State / W.S. 17-29-201): "
            "Domestic LLCs are formed by filing Articles of Organization online via WyoBiz (https://wyobiz.wyo.gov) "
            "or by mail with a $100.00 filing fee (plus processing fee if online). "
            "The LLC name must contain a statutory designator such as 'Limited Liability Company', 'LLC', or 'L.L.C.'. "
            "Every Wyoming LLC must continuously maintain a Wyoming Registered Agent with a physical Wyoming street "
            "address and written consent to appointment."
        ),
    },
    {
        "source_id": "wy_llc_articles_pdf",
        "jurisdiction": "Wyoming",
        "title": "Wyoming Secretary of State - LLC Articles of Organization (Official PDF)",
        "url": "https://sos.wyo.gov/Forms/Business/LLC/LLC-ArticlesOrganization.pdf",
        "fallback_summary": (
            "Wyoming LLC Articles of Organization Form (SOS): Requires LLC name with statutory designator, "
            "registered agent name & physical Wyoming street address with signed Consent to Appointment, "
            "mailing & principal office addresses, organizer signature, and $100.00 filing fee payable to "
            "Wyoming Secretary of State."
        ),
    },
    {
        "source_id": "wy_fee_schedule_pdf",
        "jurisdiction": "Wyoming",
        "title": "Wyoming Secretary of State - Business Division Filing Fee Schedule (PDF)",
        "url": "https://sos.wyo.gov/Business/docs/BusinessFees.pdf",
        "fallback_summary": (
            "Wyoming Business Filing Fees: Domestic LLC Articles of Organization $100.00; Foreign LLC Certificate of "
            "Authority $150.00; Name Reservation $60.00; Annual Report License Tax $60.00 minimum or $0.0002 per "
            "dollar of Wyoming assets, whichever is greater."
        ),
    },
    {
        "source_id": "wy_sos_forms",
        "jurisdiction": "Wyoming",
        "title": "Wyoming Secretary of State - LLC Forms, Annual Reports & License Tax",
        "url": "https://sos.wyo.gov/Forms/default.aspx",
        "fallback_summary": (
            "Wyoming LLC Annual Report & License Tax (W.S. 17-29-209): "
            "Wyoming LLCs must file an Annual Report every year on the first day of the anniversary month of formation "
            "(available up to 120 days before due). The annual license tax is $60.00 minimum OR $0.0002 (two-tenths of "
            "one mill) per dollar of assets located and employed in Wyoming, whichever is greater (plus small online "
            "convenience fee). Failure to file and pay within 60 days after the due date results in administrative dissolution."
        ),
    },
    {
        "source_id": "irs_pub_3402",
        "jurisdiction": "Federal (IRS)",
        "title": "IRS Publication 3402 - Taxation of Limited Liability Companies",
        "url": "https://www.irs.gov/pub/irs-pdf/p3402.pdf",
        "fallback_summary": (
            "IRS Publication 3402 (Taxation of Limited Liability Companies): "
            "By default, a single-member LLC is treated as a 'disregarded entity' for federal income tax purposes—its "
            "income and expenses are reported on the owner's return (e.g., Form 1040 Schedule C, E, or F). "
            "A multi-member LLC is classified by default as a partnership and files Form 1065 with Schedule K-1 for each member. "
            "An LLC may elect corporate tax treatment by filing Form 8832 (C corporation, Form 1120) or Form 2553 "
            "(S corporation, Form 1120-S, if eligible). Even if disregarded for income tax, a single-member LLC is treated "
            "as a separate entity for federal employment taxes and certain excise taxes and must use its own name and EIN."
        ),
    },
    {
        "source_id": "irs_smllc",
        "jurisdiction": "Federal (IRS)",
        "title": "IRS - Single Member Limited Liability Companies",
        "url": "https://www.irs.gov/businesses/small-businesses-self-employed/single-member-limited-liability-companies",
        "fallback_summary": (
            "IRS Single-Member LLC Guidance: A single-member LLC without employees or excise tax liability generally "
            "does not need an EIN for federal income tax and uses the owner's SSN or ITIN, though banks and states "
            "frequently require an EIN. An EIN IS required if the SMLLC has employees, owes excise taxes, or is a "
            "foreign-owned U.S. disregarded entity required to file Form 5472 with a pro forma Form 1120."
        ),
    },
    {
        "source_id": "irs_form_ss4_inst",
        "jurisdiction": "Federal (IRS)",
        "title": "IRS Instructions for Form SS-4 (Application for Employer Identification Number)",
        "url": "https://www.irs.gov/pub/irs-pdf/iss4.pdf",
        "fallback_summary": (
            "IRS Form SS-4 Instructions for LLCs: On Line 8a check 'Yes' that the entity is an LLC; on Line 8b enter the "
            "number of LLC members. On Line 9a (Type of entity): a single-member disregarded entity checks 'Other' and "
            "writes 'Disregarded entity' (or 'Foreign-owned U.S. disregarded entity-Form 5472'); a multi-member LLC taxed "
            "as a partnership checks 'Partnership'; an LLC electing C-corp or S-corp taxation checks 'Corporation' and "
            "enters Form 1120 or 1120-S. Domestic applicants with an SSN/ITIN can apply online free at irs.gov; foreign "
            "applicants without a U.S. TIN apply by phone, fax, or mail."
        ),
    },
    {
        "source_id": "irs_llc_general",
        "jurisdiction": "Federal (IRS)",
        "title": "IRS - Limited Liability Company (LLC) Federal Tax Overview",
        "url": "https://www.irs.gov/businesses/small-businesses-self-employed/limited-liability-company-llc",
        "fallback_summary": (
            "IRS LLC Overview: LLCs are state-law business structures. Depending on elections made by the LLC and the "
            "number of members, the IRS treats an LLC as a corporation, partnership, or part of the owner's tax return "
            "(disregarded entity). Changing classification via Form 8832 triggers the 60-month limitation rule on "
            "subsequent elective changes (with exceptions for initial formation elections)."
        ),
    },
]

KNOWLEDGE_BLUEPRINT: list[dict[str, Any]] = [
    {
        "doc_id": "wy-llc-formation-articles",
        "title": "Wyoming LLC Formation & Articles of Organization",
        "jurisdiction": "Wyoming",
        "topic": "Formation & Filing",
        "sources": ["wy_llc_articles_pdf", "wy_fee_schedule_pdf", "wy_sos_start"],
    },
    {
        "doc_id": "wy-llc-naming-rules",
        "title": "Wyoming LLC Naming Requirements & Restricted Words",
        "jurisdiction": "Wyoming",
        "topic": "Entity Naming",
        "sources": ["wy_llc_articles_pdf", "wy_sos_start"],
    },
    {
        "doc_id": "wy-llc-registered-agent",
        "title": "Wyoming Registered Agent Rules & Consent Requirements",
        "jurisdiction": "Wyoming",
        "topic": "Registered Agent",
        "sources": ["wy_llc_articles_pdf", "wy_sos_start"],
    },
    {
        "doc_id": "wy-llc-annual-report-tax",
        "title": "Wyoming LLC Annual Report Deadlines, Fees & License Tax",
        "jurisdiction": "Wyoming",
        "topic": "Annual Compliance",
        "sources": ["wy_fee_schedule_pdf", "wy_sos_forms", "wy_sos_start"],
    },
    {
        "doc_id": "wy-llc-dissolution-reinstatement",
        "title": "Wyoming LLC Delinquency, Administrative Dissolution & Good Standing",
        "jurisdiction": "Wyoming",
        "topic": "Good Standing & Dissolution",
        "sources": ["wy_sos_forms"],
    },
    {
        "doc_id": "irs-ein-requirements-llc",
        "title": "When a Wyoming LLC Needs an IRS Employer Identification Number (EIN)",
        "jurisdiction": "Federal (IRS)",
        "topic": "EIN Eligibility & Triggers",
        "sources": ["irs_smllc", "irs_pub_3402"],
    },
    {
        "doc_id": "irs-form-ss4-llc-guide",
        "title": "How to Complete IRS Form SS-4 for Single-Member & Multi-Member LLCs",
        "jurisdiction": "Federal (IRS)",
        "topic": "Form SS-4 & EIN Application",
        "sources": ["irs_form_ss4_inst", "irs_smllc"],
    },
    {
        "doc_id": "irs-single-member-disregarded-entity",
        "title": "Single-Member LLC Default Taxation (Disregarded Entity & Schedule C/E/F)",
        "jurisdiction": "Federal (IRS)",
        "topic": "Single-Member LLC Tax",
        "sources": ["irs_pub_3402", "irs_smllc"],
    },
    {
        "doc_id": "irs-multi-member-partnership",
        "title": "Multi-Member LLC Default Taxation (Partnership, Form 1065 & Schedule K-1)",
        "jurisdiction": "Federal (IRS)",
        "topic": "Multi-Member LLC Tax",
        "sources": ["irs_pub_3402", "irs_llc_general"],
    },
    {
        "doc_id": "irs-llc-corporate-elections",
        "title": "LLC Tax Elections: C-Corp (Form 8832) vs. S-Corp (Form 2553)",
        "jurisdiction": "Federal (IRS)",
        "topic": "Entity Classification Elections",
        "sources": ["irs_pub_3402", "irs_llc_general"],
    },
    {
        "doc_id": "irs-llc-employment-excise-tax",
        "title": "LLC Employment & Excise Taxes (Separate Entity Rule for Disregarded LLCs)",
        "jurisdiction": "Federal (IRS)",
        "topic": "Payroll & Excise Taxes",
        "sources": ["irs_pub_3402", "irs_smllc"],
    },
    {
        "doc_id": "irs-foreign-owned-smllc-5472",
        "title": "Foreign-Owned Single-Member U.S. LLCs: EIN & Form 5472 Obligations",
        "jurisdiction": "Federal (IRS)",
        "topic": "Foreign-Owned LLC Compliance",
        "sources": ["irs_smllc", "irs_form_ss4_inst"],
    },
    {
        "doc_id": "wy-plus-irs-startup-checklist",
        "title": "End-to-End Wyoming LLC + IRS Tax Setup Sequence for Founders",
        "jurisdiction": "Wyoming + Federal (IRS)",
        "topic": "Formation & Tax Sequence",
        "sources": ["wy_sos_start", "wy_sos_forms", "irs_smllc", "irs_form_ss4_inst"],
    },
    {
        "doc_id": "wy-llc-out-of-state-operations",
        "title": "Operating a Wyoming LLC in Another State vs. In-State Assets",
        "jurisdiction": "Wyoming + Federal (IRS)",
        "topic": "Multi-State & Asset Rules",
        "sources": ["wy_sos_forms", "irs_llc_general"],
    },
]


class _HTMLTextExtractor(HTMLParser):
    """Minimal stdlib HTML-to-text extractor skipping scripts, styles, and nav noise."""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg", "nav", "footer"}:
            self._skip_depth += 1
        elif tag.lower() in {"p", "div", "li", "h1", "h2", "h3", "h4", "tr", "br"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg", "nav", "footer"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            txt = " ".join(data.split())
            if txt:
                self._chunks.append(txt + " ")

    def text(self) -> str:
        raw = "".join(self._chunks)
        lines = [" ".join(ln.split()) for ln in raw.splitlines()]
        return "\n".join(ln for ln in lines if ln)


def _llm_complete(messages: list[dict[str, str]], temperature: float = 0.2) -> str:
    """Call OpenAI GPT if OPENAI_API_KEY is configured, otherwise use local Ollama."""
    if cfg.openai_api_key:
        r = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {cfg.openai_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": cfg.openai_model,
                "messages": messages,
                "temperature": temperature,
            },
            timeout=120,
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    return ollama_chat(messages, stream=False)


# ---------------- STEP 1 & 2: COLLECT OFFICIAL SOURCES ----------------

def collect_official_sources(
    raw_dir: Path | None = None,
    output_jsonl: Path | None = None,
    live_fetch: bool = True,
) -> list[dict[str, Any]]:
    """Collect official Wyoming LLC and IRS EIN/LLC taxation texts (live + local + fallback)."""
    records: list[dict[str, Any]] = []
    fetched_at = datetime.now(timezone.utc).isoformat()

    for src in OFFICIAL_SOURCES:
        extracted_text = ""
        status = "curated_fallback"

        if live_fetch:
            try:
                resp = requests.get(src["url"], headers=HTTP_HEADERS, timeout=20)
                if resp.ok and resp.content:
                    ctype = (resp.headers.get("content-type") or "").lower()
                    if src["url"].lower().endswith(".pdf") or "application/pdf" in ctype:
                        pages = extract_pdf_pages(resp.content)
                        extracted_text = "\n\n".join(
                            f"[PDF p. {p.pdf_page}]\n{p.text}" for p in pages if p.text.strip()
                        )
                    else:
                        parser = _HTMLTextExtractor()
                        parser.feed(resp.text)
                        extracted_text = parser.text()
                    if len(extracted_text.strip()) >= 300:
                        status = "live_fetched"
            except Exception:
                pass

        if status != "live_fetched":
            extracted_text = src["fallback_summary"]
        else:
            # Trim very long web/PDF dumps and keep statutory summary anchor if HTML was navigation-heavy.
            extracted_text = extracted_text[:12000]
            if not src["url"].lower().endswith(".pdf"):
                extracted_text = f"{src['fallback_summary']}\n\n[Live Page Excerpt]\n{extracted_text}"

        records.append(
            {
                "source_id": src["source_id"],
                "jurisdiction": src["jurisdiction"],
                "title": src["title"],
                "url": src["url"],
                "fetch_status": status,
                "collected_at": fetched_at,
                "text": extracted_text,
            }
        )

    # Also ingest any manually downloaded official PDFs/TXT/HTML files in raw_dir.
    if raw_dir and raw_dir.exists():
        for file_path in sorted(raw_dir.iterdir()):
            if not file_path.is_file():
                continue
            ext = file_path.suffix.lower()
            if ext == ".pdf":
                pages = extract_pdf_pages(file_path.read_bytes())
                text = "\n\n".join(f"[PDF p. {p.pdf_page}]\n{p.text}" for p in pages if p.text.strip())
            elif ext in {".txt", ".md"}:
                text = file_path.read_text(encoding="utf-8", errors="replace").strip()
            elif ext in {".html", ".htm"}:
                parser = _HTMLTextExtractor()
                parser.feed(file_path.read_text(encoding="utf-8", errors="replace"))
                text = parser.text()
            else:
                continue

            if text:
                records.append(
                    {
                        "source_id": f"local_{file_path.stem}",
                        "jurisdiction": "Wyoming" if "wy" in file_path.stem.lower() else "Federal (IRS)",
                        "title": file_path.stem.replace("_", " ").title(),
                        "url": f"file://{file_path.name}",
                        "fetch_status": "local_file",
                        "collected_at": fetched_at,
                        "text": text[:12000],
                    }
                )

    if output_jsonl:
        save_jsonl(records, output_jsonl)
    return records


# ---------------- STEP 3: GENERATE 10-20 KNOWLEDGE DOCUMENTS ----------------

def generate_knowledge_documents(
    sources: list[dict[str, Any]],
    count: int = 12,
    use_llm: bool = True,
) -> list[dict[str, Any]]:
    """Synthesize 10-20 structured, citation-grounded knowledge documents from official sources."""
    target_count = max(10, min(count, len(KNOWLEDGE_BLUEPRINT)))
    src_map = {s["source_id"]: s for s in sources}
    docs: list[dict[str, Any]] = []

    for spec in KNOWLEDGE_BLUEPRINT[:target_count]:
        matched_sources = [src_map[sid] for sid in spec["sources"] if sid in src_map]
        source_urls = [s["url"] for s in matched_sources]
        source_context = "\n\n".join(
            f"SOURCE [{s['source_id']}] ({s['title']} - {s['url']}):\n{s['text'][:3500]}"
            for s in matched_sources
        )

        content = ""
        if use_llm:
            prompt = (
                f"Write a concise, accurate legal/tax reference document titled '{spec['title']}' "
                f"(Jurisdiction: {spec['jurisdiction']}, Topic: {spec['topic']}).\n"
                "Rules:\n"
                "1. Rely ONLY on facts present in the official source excerpts below.\n"
                "2. Do NOT invent fees, statutory numbers, form lines, or deadlines.\n"
                "3. Format cleanly in Markdown with sections: ## Overview, ## Key Rules & Requirements, "
                "## Forms, Fees & Deadlines, and ## Official Citations.\n"
                "4. Keep length around 250-450 words.\n\n"
                f"{source_context}"
            )
            try:
                content = _llm_complete(
                    [
                        {"role": "system", "content": "You are a precise legal & IRS tax technical writer."},
                        {"role": "user", "content": prompt},
                    ]
                ).strip()
            except Exception:
                content = ""

        if not content:
            content = (
                f"## Overview\n{spec['title']} ({spec['jurisdiction']}).\n\n"
                "## Official Source Summary\n"
                + "\n\n".join(s["text"][:1200] for s in matched_sources)
                + "\n\n## Official Citations\n"
                + "\n".join(f"- [{s['title']}]({s['url']})" for s in matched_sources)
            )

        docs.append(
            {
                "doc_id": spec["doc_id"],
                "title": spec["title"],
                "jurisdiction": spec["jurisdiction"],
                "topic": spec["topic"],
                "source_urls": source_urls,
                "authority_type": "synthesized_official_guidance",
                "content": content,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    return docs


# ---------------- STEP 4: GENERATE SYNTHETIC QUESTIONS & SCENARIOS ----------------

CURATED_EDGE_QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "q-wy-fee-01",
        "question": "How much does it cost to file Wyoming LLC Articles of Organization, and what must the LLC name include?",
        "category": "wyoming_formation",
        "is_edge_case": False,
        "expected_doc_ids": ["wy-llc-formation-articles", "wy-llc-naming-rules"],
        "expected_keywords": ["100", "WyoBiz"],
    },
    {
        "id": "q-wy-annual-02",
        "question": "When is a Wyoming LLC Annual Report due, how is the license tax calculated if the LLC has $500,000 in Wyoming assets, and what happens if I file 70 days late?",
        "category": "wyoming_compliance",
        "is_edge_case": True,
        "expected_doc_ids": ["wy-llc-annual-report-tax", "wy-llc-dissolution-reinstatement"],
        "expected_keywords": ["anniversary", "60", "dissolution"],
    },
    {
        "id": "q-irs-ein-03",
        "question": "I formed a single-member Wyoming LLC with no employees and no excise taxes. Does the IRS require an EIN, and why might I still get one?",
        "category": "irs_ein",
        "is_edge_case": False,
        "expected_doc_ids": ["irs-ein-requirements-llc"],
        "expected_keywords": ["disregarded", "bank"],
    },
    {
        "id": "q-irs-ss4-04",
        "question": "On IRS Form SS-4, what should a single-member disregarded LLC enter on Lines 8a, 8b, and 9a?",
        "category": "irs_ss4",
        "is_edge_case": True,
        "expected_doc_ids": ["irs-form-ss4-llc-guide"],
        "expected_keywords": ["8a", "9a", "Disregarded entity"],
    },
    {
        "id": "q-irs-emp-05",
        "question": "If my single-member LLC is a disregarded entity for income tax, can I report payroll taxes under my personal SSN instead of an LLC EIN?",
        "category": "irs_employment_tax",
        "is_edge_case": True,
        "expected_doc_ids": ["irs-llc-employment-excise-tax", "irs-ein-requirements-llc"],
        "expected_keywords": ["separate", "EIN", "employment"],
    },
    {
        "id": "q-irs-foreign-06",
        "question": "I am a non-U.S. resident who formed a single-member Wyoming LLC with no U.S. employees. Do I need an EIN and what form applies?",
        "category": "foreign_owned_llc",
        "is_edge_case": True,
        "expected_doc_ids": ["irs-foreign-owned-smllc-5472", "irs-ein-requirements-llc"],
        "expected_keywords": ["5472", "EIN"],
    },
    {
        "id": "q-irs-elect-07",
        "question": "What IRS forms does an LLC file to be taxed as a C corporation versus an S corporation, and how is a multi-member LLC taxed by default?",
        "category": "irs_tax_classification",
        "is_edge_case": False,
        "expected_doc_ids": ["irs-llc-corporate-elections", "irs-multi-member-partnership"],
        "expected_keywords": ["8832", "2553", "1065"],
    },
]


def generate_synthetic_questions(
    docs: list[dict[str, Any]],
    extra_count: int = 5,
    use_llm: bool = True,
) -> list[dict[str, Any]]:
    """Combine curated edge-case scenarios with LLM-generated realistic customer questions."""
    questions = list(CURATED_EDGE_QUESTIONS)
    if not use_llm or extra_count <= 0:
        return questions

    doc_summaries = "\n".join(f"- {d['doc_id']}: {d['title']} ({d['topic']})" for d in docs)
    prompt = (
        f"Generate {extra_count} realistic startup founder questions covering Wyoming LLC formation and IRS EIN/LLC taxation.\n"
        "Return ONLY a JSON array where each object has keys: "
        '"question" (string), "category" (string), "is_edge_case" (boolean), '
        '"expected_doc_ids" (array of matching doc_id strings from the list below), "expected_keywords" (array of 2-3 keywords).\n\n'
        f"Available doc_ids:\n{doc_summaries}"
    )
    try:
        raw = _llm_complete(
            [
                {"role": "system", "content": "Output valid JSON array only. No markdown fences."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.4,
        )
        match = re.search(r"\[.*\]", raw, flags=re.S)
        if match:
            parsed = json.loads(match.group(0))
            for idx, item in enumerate(parsed[:extra_count], start=1):
                if isinstance(item, dict) and item.get("question"):
                    questions.append(
                        {
                            "id": f"q-syn-{idx:02d}",
                            "question": str(item["question"]),
                            "category": str(item.get("category", "synthetic")),
                            "is_edge_case": bool(item.get("is_edge_case", False)),
                            "expected_doc_ids": list(item.get("expected_doc_ids") or []),
                            "expected_keywords": list(item.get("expected_keywords") or []),
                        }
                    )
    except Exception:
        pass

    return questions


# ---------------- STEP 5: SAVE / LOAD JSONL ----------------

def save_jsonl(records: list[dict[str, Any]], path: Path) -> Path:
    """Write a list of dicts as UTF-8 JSONL."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a UTF-8 JSONL file into a list of dicts."""
    items: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s:
                items.append(json.loads(s))
    return items


# ---------------- STEP 6: CHUNK & STORE IN POSTGRESQL + PGVECTOR ----------------

def chunk_knowledge_doc(doc: dict[str, Any], max_chars: int = 900) -> list[dict[str, Any]]:
    """Split a JSONL knowledge document cleanly on headings and paragraphs."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", doc["content"]) if p.strip()]
    chunks: list[dict[str, Any]] = []
    buf: list[str] = []
    cur_section = doc["title"]
    src_label = ", ".join(doc.get("source_urls") or [])

    def flush() -> None:
        if not buf:
            return
        idx = len(chunks)
        body = "\n\n".join(buf)
        header = (
            f"[Document: {doc['title']} | Jurisdiction: {doc['jurisdiction']} | "
            f"Section: {cur_section} | Sources: {src_label}]"
        )
        chunks.append(
            {
                "doc_id": doc["doc_id"],
                "chunk_index": idx,
                "title": doc["title"],
                "jurisdiction": doc["jurisdiction"],
                "topic": doc["topic"],
                "source_urls": doc.get("source_urls") or [],
                "authority_type": doc.get("authority_type", "synthesized_official_guidance"),
                "content": f"{header}\n{body}",
                "metadata": {"section": cur_section, "doc_id": doc["doc_id"]},
            }
        )
        buf.clear()

    for para in paragraphs:
        if para.startswith("#"):
            flush()
            cur_section = para.lstrip("# ").strip()[:120]
        if sum(len(x) for x in buf) + len(para) + 2 > max_chars and buf:
            flush()
        buf.append(para)
    flush()
    return chunks


def ingest_jsonl_to_pgvector(jsonl_path: Path, clear_existing: bool = True) -> dict[str, Any]:
    """Chunk JSONL documents, batch-embed via Ollama, and store in PostgreSQL + pgvector."""
    db_init()
    docs = load_jsonl(jsonl_path)
    all_chunks: list[dict[str, Any]] = []
    for doc in docs:
        all_chunks.extend(chunk_knowledge_doc(doc))

    if not all_chunks:
        return {"documents": 0, "chunks": 0, "pgvector": db.PGVECTOR_ENABLED}

    vectors = embed_batch([ch["content"] for ch in all_chunks], batch_size=16)

    with pool.connection() as c:
        with c.cursor() as q:
            if clear_existing:
                q.execute("TRUNCATE TABLE knowledge_chunks RESTART IDENTITY")
            for ch, vec in zip(all_chunks, vectors):
                if db.PGVECTOR_ENABLED:
                    q.execute(
                        """
                        INSERT INTO knowledge_chunks(
                            doc_id, chunk_index, title, jurisdiction, topic,
                            source_urls, authority_type, content, embedding, embedding_jsonb, metadata
                        ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s::vector, %s::jsonb, %s::jsonb)
                        ON CONFLICT (doc_id, chunk_index) DO UPDATE SET
                            title = EXCLUDED.title,
                            content = EXCLUDED.content,
                            embedding = EXCLUDED.embedding,
                            embedding_jsonb = EXCLUDED.embedding_jsonb,
                            source_urls = EXCLUDED.source_urls,
                            metadata = EXCLUDED.metadata
                        """,
                        (
                            ch["doc_id"],
                            ch["chunk_index"],
                            ch["title"],
                            ch["jurisdiction"],
                            ch["topic"],
                            json.dumps(ch["source_urls"]),
                            ch["authority_type"],
                            ch["content"],
                            to_pgvector_literal(vec),
                            json.dumps(vec),
                            json.dumps(ch["metadata"]),
                        ),
                    )
                else:
                    q.execute(
                        """
                        INSERT INTO knowledge_chunks(
                            doc_id, chunk_index, title, jurisdiction, topic,
                            source_urls, authority_type, content, embedding_jsonb, metadata
                        ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s::jsonb, %s::jsonb)
                        ON CONFLICT (doc_id, chunk_index) DO UPDATE SET
                            title = EXCLUDED.title,
                            content = EXCLUDED.content,
                            embedding_jsonb = EXCLUDED.embedding_jsonb,
                            source_urls = EXCLUDED.source_urls,
                            metadata = EXCLUDED.metadata
                        """,
                        (
                            ch["doc_id"],
                            ch["chunk_index"],
                            ch["title"],
                            ch["jurisdiction"],
                            ch["topic"],
                            json.dumps(ch["source_urls"]),
                            ch["authority_type"],
                            ch["content"],
                            json.dumps(vec),
                            json.dumps(ch["metadata"]),
                        ),
                    )
        c.commit()

    return {
        "documents": len(docs),
        "chunks": len(all_chunks),
        "pgvector_enabled": db.PGVECTOR_ENABLED,
    }


# ---------------- STEP 7: TEST RAG WITH CUSTOMER QUESTIONS ----------------

def test_rag_with_questions(
    questions_jsonl: Path,
    uid: str = "demo-user",
    generate_answers: bool = True,
    output_report: Path | None = None,
) -> dict[str, Any]:
    """Run synthetic & real customer questions against the RAG system and score recall."""
    db_init()
    questions = load_jsonl(questions_jsonl)
    results: list[dict[str, Any]] = []
    retrieval_hits = 0
    keyword_passes = 0

    for item in questions:
        q_text = item["question"]
        hits = retrieve(uid, q_text, top_k=max(cfg.top_k, 5))
        retrieved_ids = [h.get("doc_id") or h.get("item_id") for h in hits]
        expected_ids = item.get("expected_doc_ids") or []
        doc_hit = bool(set(expected_ids) & set(retrieved_ids)) if expected_ids else bool(hits)
        if doc_hit:
            retrieval_hits += 1

        answer = ""
        kw_pass = True
        if generate_answers:
            evidence = "\n\n".join(
                f"[{i}] [Citation: {h['citation']}]\n{h['content']}" for i, h in enumerate(hits, start=1)
            ) or "No relevant evidence retrieved."
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are AI Startup Lawyer & Tax Advisor. Answer strictly from the retrieved evidence below, "
                        "cite inline using [1], [2] with source names/URLs, and state explicitly if information is missing.\n\n"
                        f"{evidence}"
                    ),
                },
                {"role": "user", "content": q_text},
            ]
            answer = ollama_chat(messages, stream=False)
            expected_kws = item.get("expected_keywords") or []
            if expected_kws:
                lower_ans = answer.lower()
                kw_pass = any(str(kw).lower() in lower_ans for kw in expected_kws)
        if kw_pass:
            keyword_passes += 1

        results.append(
            {
                "id": item.get("id"),
                "question": q_text,
                "is_edge_case": item.get("is_edge_case", False),
                "doc_hit": doc_hit,
                "keyword_pass": kw_pass,
                "expected_doc_ids": expected_ids,
                "retrieved_doc_ids": retrieved_ids,
                "top_citations": [h["citation"] for h in hits[:3]],
                "answer": answer,
            }
        )

    summary = {
        "total_questions": len(questions),
        "retrieval_hit_rate": round(retrieval_hits / len(questions), 3) if questions else 0.0,
        "keyword_pass_rate": round(keyword_passes / len(questions), 3) if questions else 0.0,
        "pgvector_enabled": db.PGVECTOR_ENABLED,
        "results": results,
    }
    if output_report:
        output_report.parent.mkdir(parents=True, exist_ok=True)
        output_report.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary

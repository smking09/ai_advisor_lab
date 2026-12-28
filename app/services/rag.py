import json
import math
import re
import time
from datetime import datetime
from fastapi import HTTPException

from app import db
from app.config import cfg
from app.db import pool
from app.services.ollama import embed, embed_batch, embed_batch_with_meta
from app.services.pdf_parser import StructuredChunk, ocr_status, parse_law_pdf

LEGAL_REF_RE = re.compile(
    r"(?:"
    r"§\s*\d+(?:\.\d+[A-Za-z0-9()\-]*)?|"
    r"section\s+\d+[A-Za-z]?(?:\([a-zA-Z0-9]+\))*|"
    r"W\.S\.\s*[\d\-]+|"
    r"Form\s+(?:SS-4|8832|2553|1065|1120(?:-S)?|5472|1040)|"
    r"Pub(?:lication)?\.?\s*\d+|"
    r"T\.D\.\s*\d+|"
    r"Notice\s+\d{4}[–\-]\d+|"
    r"Rev\.\s*Proc\.\s*\d{4}[–\-]\d+|"
    r"Rev\.\s*Rul\.\s*\d{4}[–\-]\d+|"
    r"Announcement\s+\d{4}[–\-]\d+|"
    r"26\s+(?:U\.S\.C\.|CFR)\s*§?\s*[\d\.A-Za-z()\-]+"
    r")",
    re.I,
)


def cosine(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two embedding vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def to_pgvector_literal(vec: list[float]) -> str:
    """Format a Python float list as a pgvector literal string."""
    return "[" + ",".join(f"{x:.8f}" for x in vec) + "]"


def _chunk_plain_text(filename: str, text: str, max_chars: int = 1000) -> list[StructuredChunk]:
    """Split TXT/MD files cleanly along heading and paragraph boundaries."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[StructuredChunk] = []
    cur_heading = filename
    buf: list[str] = []

    def flush() -> None:
        if not buf:
            return
        body = "\n\n".join(buf)
        idx = len(chunks)
        citation = f"{filename}, {cur_heading}" if cur_heading != filename else f"{filename} (section {idx + 1})"
        chunks.append(
            StructuredChunk(
                chunk_index=idx,
                content=f"[Citation: {citation}]\n{body}",
                clean_text=body,
                pdf_page=1,
                irb_page=None,
                bulletin_no=None,
                part=None,
                item_id=None,
                authority_type="text_document",
                is_authoritative=True,
                section_path=cur_heading,
                citation=citation,
                metadata={"authority_type": "text_document", "is_authoritative": True},
            )
        )
        buf.clear()

    for para in paragraphs:
        if para.startswith("#"):
            flush()
            cur_heading = para.lstrip("# ").strip()[:120]
        if sum(len(x) for x in buf) + len(para) + 2 > max_chars and buf:
            flush()
        buf.append(para)
    flush()
    return chunks


def ingest_document(uid: str, filename: str | None, content_type: str | None, raw: bytes) -> dict:
    """Parse, cleanly phrase, chunk, batch-embed, and persist an uploaded law/text document."""
    if len(raw) > cfg.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "File too large")

    fname = filename or "uploaded_document"
    lower = fname.lower()
    if lower.endswith(".pdf"):
        chunks, parsed_md = parse_law_pdf(raw, fname)
        if not chunks:
            status = ocr_status()
            hint = (
                "OCR tried but no readable text was detected."
                if status["available"]
                else "Install pytesseract + Pillow + Tesseract binary to enable OCR fallback."
            )
            raise HTTPException(400, f"No selectable text found; scanned PDFs need OCR. {hint}")
        total_chars = sum(len(ch.clean_text) for ch in chunks)
        ocr_pages = sorted({c.pdf_page for c in chunks if c.metadata.get("ocr_used")})
        doc_meta = {
            "bulletin_no": next((c.bulletin_no for c in chunks if c.bulletin_no), None),
            "pages": max((c.pdf_page for c in chunks), default=0),
            "items": sorted({c.item_id for c in chunks if c.item_id}),
            "ocr_pages": ocr_pages,
            "ocr_used": bool(ocr_pages),
        }
    elif lower.endswith((".txt", ".md")):
        parsed_md = raw.decode("utf-8", errors="replace").strip()
        if not parsed_md:
            raise HTTPException(400, "Uploaded file is empty")
        chunks = _chunk_plain_text(fname, parsed_md)
        total_chars = len(parsed_md)
        doc_meta = {"pages": 1, "items": []}
    else:
        raise HTTPException(400, "Only PDF, TXT and MD supported")

    vectors = embed_batch([ch.content for ch in chunks], batch_size=16)

    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "INSERT INTO documents(user_id,filename,content_type,parsed_markdown,metadata) "
                "VALUES(%s,%s,%s,%s,%s::jsonb) RETURNING id",
                (uid, fname, content_type, parsed_md, json.dumps(doc_meta)),
            )
            did = q.fetchone()[0]
            for ch, vec in zip(chunks, vectors):
                q.execute(
                    "INSERT INTO document_chunks("
                    "document_id,user_id,chunk_index,content,embedding,"
                    "pdf_page,irb_page,item_id,section_path,citation,metadata"
                    ") VALUES(%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s::jsonb)",
                    (
                        did,
                        uid,
                        ch.chunk_index,
                        ch.content,
                        json.dumps(vec),
                        ch.pdf_page,
                        ch.irb_page,
                        ch.item_id,
                        ch.section_path,
                        ch.citation,
                        json.dumps(ch.metadata),
                    ),
                )
        c.commit()

    return {
        "document_id": did,
        "filename": fname,
        "characters": total_chars,
        "chunks": len(chunks),
        "metadata": doc_meta,
    }


def ingest_document_stream(uid: str, filename: str | None, content_type: str | None, raw: bytes):
    """Yield live progress stages while parsing, chunking, embedding, and saving a document."""
    started = time.perf_counter()
    if len(raw) > cfg.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "File too large")

    fname = filename or "uploaded_document"
    lower = fname.lower()
    yield {
        "stage": "parsing",
        "label": f"Parsing {fname} layout & structure...",
        "model": None,
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    if lower.endswith(".pdf"):
        chunks, parsed_md = parse_law_pdf(raw, fname)
        if not chunks:
            status = ocr_status()
            hint = (
                "OCR tried but no readable text was detected."
                if status["available"]
                else "Install pytesseract + Pillow + Tesseract binary to enable OCR fallback."
            )
            raise HTTPException(400, f"No selectable text found; scanned PDFs need OCR. {hint}")
        total_chars = sum(len(ch.clean_text) for ch in chunks)
        ocr_pages = sorted({c.pdf_page for c in chunks if c.metadata.get("ocr_used")})
        doc_meta = {
            "bulletin_no": next((c.bulletin_no for c in chunks if c.bulletin_no), None),
            "bulletin_date": next(
                (c.metadata.get("bulletin_date") for c in chunks if c.metadata.get("bulletin_date")), None
            ),
            "pages": max((c.pdf_page for c in chunks), default=0),
            "items": sorted({c.item_id for c in chunks if c.item_id}),
            "ocr_pages": ocr_pages,
            "ocr_used": bool(ocr_pages),
        }
    elif lower.endswith((".txt", ".md")):
        parsed_md = raw.decode("utf-8", errors="replace").strip()
        if not parsed_md:
            raise HTTPException(400, "Uploaded file is empty")
        chunks = _chunk_plain_text(fname, parsed_md)
        total_chars = len(parsed_md)
        doc_meta = {"pages": 1, "items": []}
    else:
        raise HTTPException(400, "Only PDF, TXT and MD supported")

    yield {
        "stage": "chunked",
        "label": f"Extracted {len(chunks)} structured chunks ({total_chars:,} chars)",
        "model": cfg.ollama_embed_model,
        "chunks_total": len(chunks),
        "bulletin_date": doc_meta.get("bulletin_date"),
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    batch_size = 16
    vectors: list[list[float]] = []
    embed_tokens = 0
    embed_ms = 0
    for i in range(0, len(chunks), batch_size):
        batch_texts = [ch.content for ch in chunks[i : i + batch_size]]
        vecs, emeta = embed_batch_with_meta(batch_texts, batch_size=batch_size)
        vectors.extend(vecs)
        embed_tokens += emeta["embed_tokens"]
        embed_ms += emeta["embed_ms"]
        yield {
            "stage": "embedding",
            "label": f"Embedding chunks {min(i + batch_size, len(chunks))}/{len(chunks)} via {emeta['model']}",
            "model": emeta["model"],
            "chunks_done": min(i + batch_size, len(chunks)),
            "chunks_total": len(chunks),
            "embed_tokens": embed_tokens,
            "embed_ms": embed_ms,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        }

    yield {
        "stage": "saving",
        "label": "Saving parsed document & embeddings to PostgreSQL...",
        "model": cfg.ollama_embed_model,
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "INSERT INTO documents(user_id,filename,content_type,parsed_markdown,metadata) "
                "VALUES(%s,%s,%s,%s,%s::jsonb) RETURNING id",
                (uid, fname, content_type, parsed_md, json.dumps(doc_meta)),
            )
            did = q.fetchone()[0]
            for ch, vec in zip(chunks, vectors):
                q.execute(
                    "INSERT INTO document_chunks("
                    "document_id,user_id,chunk_index,content,embedding,"
                    "pdf_page,irb_page,item_id,section_path,citation,metadata"
                    ") VALUES(%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s::jsonb)",
                    (
                        did,
                        uid,
                        ch.chunk_index,
                        ch.content,
                        json.dumps(vec),
                        ch.pdf_page,
                        ch.irb_page,
                        ch.item_id,
                        ch.section_path,
                        ch.citation,
                        json.dumps(ch.metadata),
                    ),
                )
        c.commit()

    yield {
        "done": True,
        "stage": "done",
        "document_id": did,
        "filename": fname,
        "characters": total_chars,
        "chunks": len(chunks),
        "metadata": doc_meta,
        "telemetry": {
            "embed_model": cfg.ollama_embed_model,
            "embed_tokens": embed_tokens,
            "embed_ms": embed_ms,
            "total_ms": int((time.perf_counter() - started) * 1000),
            "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        },
    }


def _keyword_boost(query: str, content: str, citation: str | None, item_id: str | None) -> float:
    """Boost chunks matching exact legal citations or meaningful query terms."""
    boost = 0.0
    haystack = f"{citation or ''} {item_id or ''} {content}".lower()

    refs = [m.group(0).lower().replace("–", "-") for m in LEGAL_REF_RE.finditer(query)]
    for ref in refs:
        compact_ref = re.sub(r"\s+", "", ref)
        if ref in haystack or compact_ref in re.sub(r"\s+", "", haystack):
            boost += 0.18

    q_terms = {t for t in re.findall(r"[a-z0-9]{4,}", query.lower())}
    if q_terms:
        hits = sum(1 for t in q_terms if t in haystack)
        boost += 0.08 * (hits / len(q_terms))

    return min(boost, 0.30)


def _retrieve_user_docs(uid: str, query: str, q_vec: list[float]) -> tuple[list[tuple[float, float, dict]], int]:
    """Score chunks uploaded by the current user and return (scored_items, total_scanned)."""
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "SELECT d.id,d.filename,d.created_at,ch.chunk_index,ch.content,ch.embedding,"
                "ch.pdf_page,ch.irb_page,ch.item_id,ch.section_path,ch.citation,ch.metadata "
                "FROM document_chunks ch JOIN documents d ON d.id=ch.document_id "
                "WHERE ch.user_id=%s",
                (uid,),
            )
            rows = q.fetchall()

    results = []
    for did, name, created_at, cidx, content, vec, pdf_page, irb_page, item_id, sec_path, citation, meta in rows:
        if isinstance(vec, str):
            vec = json.loads(vec)
        if isinstance(meta, str):
            meta = json.loads(meta)
        meta = meta or {}
        sim = cosine(q_vec, vec)
        boost = _keyword_boost(query, content or "", citation, item_id)
        is_auth = meta.get("is_authoritative", True)
        auth_adj = 0.02 if is_auth else -0.04
        total = sim + boost + auth_adj
        doc_date = meta.get("bulletin_date") or (str(created_at.date()) if created_at else None)
        results.append(
            (
                total,
                sim,
                {
                    "document_id": did,
                    "chunk_index": cidx,
                    "score": round(sim, 4),
                    "hybrid_score": round(total, 4),
                    "filename": name,
                    "content": content,
                    "pdf_page": pdf_page,
                    "irb_page": irb_page,
                    "item_id": item_id,
                    "section_path": sec_path,
                    "citation": citation or name,
                    "doc_date": doc_date,
                    "is_authoritative": is_auth,
                    "authority_type": meta.get("authority_type"),
                },
            )
        )
    return results, len(rows)


def _retrieve_global_knowledge(
    query: str, q_vec: list[float], candidate_k: int = 15
) -> tuple[list[tuple[float, float, dict]], int]:
    """Query global Wyoming/IRS knowledge chunks via pgvector + tsvector (with JSONB fallback)."""
    results: list[tuple[float, float, dict]] = []
    if db.PGVECTOR_ENABLED:
        vec_lit = to_pgvector_literal(q_vec)
        with pool.connection() as c:
            with c.cursor() as q:
                q.execute("SELECT COUNT(*) FROM knowledge_chunks WHERE embedding IS NOT NULL")
                total_global = int(q.fetchone()[0] or 0)
                q.execute(
                    """
                    SELECT doc_id, chunk_index, title, jurisdiction, topic, source_urls,
                           authority_type, content, metadata, created_at,
                           1 - (embedding <=> %s::vector) AS vec_sim,
                           ts_rank_cd(tsv, plainto_tsquery('english', %s)) AS text_rank
                    FROM knowledge_chunks
                    WHERE embedding IS NOT NULL
                    ORDER BY embedding <=> %s::vector ASC
                    LIMIT %s
                    """,
                    (vec_lit, query, vec_lit, candidate_k),
                )
                rows = q.fetchall()
        for doc_id, cidx, title, juris, topic, urls, auth_type, content, meta, created_at, vec_sim, text_rank in rows:
            sim = float(vec_sim or 0.0)
            urls = urls or []
            primary_url = urls[0] if urls else ""
            citation = f"{title} ({juris or 'Federal/State'})" + (f" [{primary_url}]" if primary_url else "")
            boost = _keyword_boost(query, content or "", citation, doc_id) + min(float(text_rank or 0.0) * 0.12, 0.15)
            total = sim + boost
            results.append(
                (
                    total,
                    sim,
                    {
                        "document_id": None,
                        "doc_id": doc_id,
                        "chunk_index": cidx,
                        "score": round(sim, 4),
                        "hybrid_score": round(total, 4),
                        "filename": f"{doc_id}.jsonl",
                        "content": content,
                        "pdf_page": None,
                        "irb_page": None,
                        "item_id": doc_id,
                        "section_path": f"{juris or 'Knowledge'} > {topic or title}",
                        "citation": citation,
                        "source_urls": urls,
                        "doc_date": str(created_at.date()) if created_at else None,
                        "is_authoritative": True,
                        "authority_type": auth_type,
                    },
                )
            )
        return results, total_global

    # Fallback when pgvector extension is not installed.
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "SELECT doc_id, chunk_index, title, jurisdiction, topic, source_urls, "
                "authority_type, content, embedding_jsonb, metadata, created_at FROM knowledge_chunks"
            )
            rows = q.fetchall()
    for doc_id, cidx, title, juris, topic, urls, auth_type, content, vec, meta, created_at in rows:
        if isinstance(vec, str):
            vec = json.loads(vec)
        if not vec:
            continue
        urls = urls or []
        primary_url = urls[0] if urls else ""
        citation = f"{title} ({juris or 'Federal/State'})" + (f" [{primary_url}]" if primary_url else "")
        sim = cosine(q_vec, vec)
        boost = _keyword_boost(query, content or "", citation, doc_id)
        total = sim + boost
        results.append(
            (
                total,
                sim,
                {
                    "document_id": None,
                    "doc_id": doc_id,
                    "chunk_index": cidx,
                    "score": round(sim, 4),
                    "hybrid_score": round(total, 4),
                    "filename": f"{doc_id}.jsonl",
                    "content": content,
                    "pdf_page": None,
                    "irb_page": None,
                    "item_id": doc_id,
                    "section_path": f"{juris or 'Knowledge'} > {topic or title}",
                    "citation": citation,
                    "source_urls": urls,
                    "doc_date": str(created_at.date()) if created_at else None,
                    "is_authoritative": True,
                    "authority_type": auth_type,
                },
            )
        )
    return results, len(rows)


def retrieve_with_telemetry(
    uid: str,
    query: str,
    top_k: int | None = None,
    q_vec: list[float] | None = None,
    embed_meta: dict | None = None,
) -> tuple[list[dict], dict]:
    """Hybrid dense + legal-citation retrieval returning (hits, search_telemetry)."""
    if q_vec is None:
        vecs, embed_meta = embed_batch_with_meta([query], batch_size=1)
        q_vec = vecs[0]
    embed_meta = embed_meta or {"model": cfg.ollama_embed_model, "embed_ms": 0, "embed_tokens": 0}

    t0 = time.perf_counter()
    limit = top_k or cfg.top_k
    user_hits, user_scanned = _retrieve_user_docs(uid, query, q_vec)
    global_hits, global_scanned = _retrieve_global_knowledge(query, q_vec)
    candidates = user_hits + global_hits
    candidates.sort(reverse=True, key=lambda x: x[0])
    hits = [item for total, sim, item in candidates[:limit] if total > 0.18 or sim > 0.15]
    search_ms = int((time.perf_counter() - t0) * 1000)

    doc_dates = list(dict.fromkeys(h["doc_date"] for h in hits if h.get("doc_date")))
    telemetry = {
        "embed_model": embed_meta["model"],
        "embed_ms": embed_meta["embed_ms"],
        "embed_tokens": embed_meta["embed_tokens"],
        "search_ms": search_ms,
        "chunks_scanned": user_scanned + global_scanned,
        "chunks_matched": len(hits),
        "pgvector": db.PGVECTOR_ENABLED,
        "doc_dates": doc_dates,
    }
    return hits, telemetry


def retrieve(uid: str, query: str, top_k: int | None = None) -> list[dict]:
    """Hybrid dense + legal-citation retrieval across user PDFs and global pgvector knowledge."""
    hits, _ = retrieve_with_telemetry(uid, query, top_k=top_k)
    return hits


def get_document_parsed(uid: str, did: int) -> dict:
    """Fetch cleanly phrased Markdown and metadata for an uploaded document."""
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "SELECT id,filename,content_type,parsed_markdown,metadata,created_at "
                "FROM documents WHERE id=%s AND user_id=%s",
                (did, uid),
            )
            row = q.fetchone()
    if not row:
        raise HTTPException(404, "Document not found")
    return {
        "id": row[0],
        "filename": row[1],
        "content_type": row[2],
        "parsed_markdown": row[3] or "",
        "metadata": row[4] or {},
        "created_at": row[5],
    }


def get_document_chunks(uid: str, did: int) -> list[dict]:
    """Fetch structured, citation-tagged chunks for an uploaded document."""
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("SELECT id FROM documents WHERE id=%s AND user_id=%s", (did, uid))
            if not q.fetchone():
                raise HTTPException(404, "Document not found")
            q.execute(
                "SELECT chunk_index,content,pdf_page,irb_page,item_id,section_path,citation,metadata "
                "FROM document_chunks WHERE document_id=%s AND user_id=%s ORDER BY chunk_index",
                (did, uid),
            )
            rows = q.fetchall()
    return [
        {
            "chunk_index": r[0],
            "content": r[1],
            "pdf_page": r[2],
            "irb_page": r[3],
            "item_id": r[4],
            "section_path": r[5],
            "citation": r[6],
            "metadata": r[7] or {},
        }
        for r in rows
    ]


def list_knowledge_docs() -> list[dict]:
    """List distinct global knowledge documents stored in knowledge_chunks."""
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "SELECT doc_id, MIN(title) AS title, MIN(jurisdiction) AS jurisdiction, "
                "MIN(topic) AS topic, COUNT(*) AS chunks, MIN(source_urls::text) AS urls "
                "FROM knowledge_chunks GROUP BY doc_id ORDER BY doc_id"
            )
            rows = q.fetchall()
    return [
        {
            "doc_id": r[0],
            "title": r[1],
            "jurisdiction": r[2],
            "topic": r[3],
            "chunks": r[4],
            "source_urls": json.loads(r[5]) if r[5] else [],
        }
        for r in rows
    ]


def get_knowledge_doc(doc_id: str) -> dict:
    """Return full reconstructed text and source URLs for a global knowledge document."""
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "SELECT chunk_index, title, jurisdiction, topic, source_urls, content "
                "FROM knowledge_chunks WHERE doc_id=%s ORDER BY chunk_index",
                (doc_id,),
            )
            rows = q.fetchall()
    if not rows:
        raise HTTPException(404, "Knowledge document not found")
    first = rows[0]
    cleaned_parts = []
    for _, _, _, _, _, content in rows:
        body = content.split("\n", 1)[1] if content.startswith("[Document:") and "\n" in content else content
        cleaned_parts.append(body.strip())
    return {
        "doc_id": doc_id,
        "title": first[1],
        "jurisdiction": first[2],
        "topic": first[3],
        "source_urls": first[4] or [],
        "content": "\n\n".join(cleaned_parts),
        "chunks": len(rows),
    }

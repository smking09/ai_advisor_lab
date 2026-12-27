import json
from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import StreamingResponse

from app.db import pool, user_id
from app.services.rag import (
    get_document_chunks,
    get_document_parsed,
    get_knowledge_doc,
    ingest_document,
    ingest_document_stream,
    list_knowledge_docs,
)

router = APIRouter()


@router.post("/api/documents/upload")
async def upload_doc(file: UploadFile = File(...), uid: str = Depends(user_id)):
    raw = await file.read()
    return ingest_document(uid, file.filename, file.content_type, raw)


@router.post("/api/documents/upload/stream")
async def upload_doc_stream(file: UploadFile = File(...), uid: str = Depends(user_id)):
    """Stream real-time PDF parsing, embedding model, token count, and DB save events."""
    raw = await file.read()

    def events():
        for evt in ingest_document_stream(uid, file.filename, file.content_type, raw):
            yield "data: " + json.dumps(evt) + "\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/api/documents")
def list_docs(uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("SELECT id,filename,metadata,created_at FROM documents WHERE user_id=%s ORDER BY id DESC", (uid,))
            rows = q.fetchall()
    return [{"id": r[0], "filename": r[1], "metadata": r[2] or {}, "created_at": r[3]} for r in rows]


@router.get("/api/documents/{did}/parsed")
def read_parsed_doc(did: int, uid: str = Depends(user_id)):
    """Return the cleanly phrased Markdown and metadata for an uploaded document."""
    return get_document_parsed(uid, did)


@router.get("/api/documents/{did}/chunks")
def read_doc_chunks(did: int, uid: str = Depends(user_id)):
    """Return structured, citation-tagged chunks for an uploaded document."""
    return {"document_id": did, "chunks": get_document_chunks(uid, did)}


@router.get("/api/knowledge")
def list_global_knowledge(_uid: str = Depends(user_id)):
    """List global Wyoming LLC and IRS knowledge documents stored in PostgreSQL."""
    return list_knowledge_docs()


@router.get("/api/knowledge/{doc_id}")
def read_global_knowledge(doc_id: str, _uid: str = Depends(user_id)):
    """Return full clean text and source URLs for a global knowledge document."""
    return get_knowledge_doc(doc_id)

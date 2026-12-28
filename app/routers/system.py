from pathlib import Path
import requests
from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse

from app import db
from app.config import cfg
from app.db import pool, user_id
from app.services.ollama import list_pulled_models, ollama_url
from app.services.pdf_parser import ocr_status

router = APIRouter()
PROJECT_ROOT = Path(__file__).resolve().parents[2]


@router.get("/")
def root():
    return {"app": "AI Advisors Lab", "docs": "/docs", "ui": "/ui", "eval": "/eval"}


@router.get("/ui", response_class=HTMLResponse)
def ui():
    p = PROJECT_ROOT / "index.html"
    if not p.exists():
        return HTMLResponse("<h1>index.html not found</h1>", status_code=404)
    return HTMLResponse(p.read_text(encoding="utf-8"))


@router.get("/health")
def health():
    db_ok = False
    try:
        with pool.connection() as c:
            with c.cursor() as q:
                q.execute("SELECT 1")
                db_ok = q.fetchone()[0] == 1
    except Exception:
        pass
    try:
        ai = requests.get(ollama_url("/api/tags"), timeout=3).ok
    except requests.RequestException:
        ai = False
    return {
        "api": "ok",
        "postgresql": db_ok,
        "pgvector": db.PGVECTOR_ENABLED,
        "ollama": ai,
        "ocr": ocr_status(),
        "chat_model": cfg.ollama_chat_model,
        "embedding_model": cfg.ollama_embed_model,
    }


@router.get("/api/models")
def models_info():
    """Return configured models and locally pulled Ollama models."""
    return {
        "active_chat_model": cfg.ollama_chat_model,
        "active_embed_model": cfg.ollama_embed_model,
        "pulled_models": list_pulled_models(),
    }


@router.get("/api/audit-logs")
def list_audit_logs(uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "SELECT id,event_type,details,created_at FROM audit_logs WHERE user_id=%s ORDER BY id DESC LIMIT 50",
                (uid,),
            )
            rows = q.fetchall()
    return [{"id": r[0], "event_type": r[1], "details": r[2], "created_at": r[3]} for r in rows]

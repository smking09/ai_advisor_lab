"""Live RAG Evaluation & Ollama Model Comparison service."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app import db
from app.config import cfg
from app.services.knowledge_pipeline import CURATED_EDGE_QUESTIONS, load_jsonl
from app.services.ollama import ollama_chat_with_meta
from app.services.rag import retrieve_with_telemetry

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
QUESTIONS_PATH = DATA_DIR / "eval_questions.jsonl"
LATEST_REPORT_PATH = DATA_DIR / "eval_results.json"
HISTORY_PATH = DATA_DIR / "eval_history.json"


def load_eval_questions() -> list[dict[str, Any]]:
    """Load saved eval_questions.jsonl, falling back to built-in curated edge questions."""
    if QUESTIONS_PATH.exists():
        loaded = load_jsonl(QUESTIONS_PATH)
        if loaded:
            return loaded
    return list(CURATED_EDGE_QUESTIONS)


def load_eval_history() -> list[dict[str, Any]]:
    """Load historical eval comparison runs from data/eval_history.json."""
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_eval_history(history: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps(history[-25:], indent=2, ensure_ascii=False), encoding="utf-8")


def get_eval_overview() -> dict[str, Any]:
    """Return latest eval report, comparison history, and question metadata."""
    latest = None
    if LATEST_REPORT_PATH.exists():
        try:
            latest = json.loads(LATEST_REPORT_PATH.read_text(encoding="utf-8"))
        except Exception:
            latest = None
    history = load_eval_history()
    if latest and not history:
        history = [
            {
                "run_id": latest.get("run_id") or "cli-latest",
                "timestamp": latest.get("timestamp"),
                "chat_model": latest.get("chat_model") or cfg.ollama_chat_model,
                "embed_model": latest.get("embed_model") or cfg.ollama_embed_model,
                "total_questions": latest.get("total_questions", 0),
                "retrieval_hit_rate": latest.get("retrieval_hit_rate", 0.0),
                "keyword_pass_rate": latest.get("keyword_pass_rate", 0.0),
                "avg_latency_ms": latest.get("avg_latency_ms"),
                "avg_tokens_per_sec": latest.get("avg_tokens_per_sec"),
                "total_tokens": latest.get("total_tokens"),
                "retrieve_only": bool(latest.get("retrieve_only", False)),
                "pgvector_enabled": bool(latest.get("pgvector_enabled", db.PGVECTOR_ENABLED)),
            }
        ]
    questions = load_eval_questions()
    return {
        "latest": latest,
        "history": list(reversed(history)),
        "question_count": len(questions),
        "questions_source": str(QUESTIONS_PATH.name) if QUESTIONS_PATH.exists() else "built_in_curated",
        "active_chat_model": cfg.ollama_chat_model,
        "active_embed_model": cfg.ollama_embed_model,
        "pgvector_enabled": db.PGVECTOR_ENABLED,
    }


def score_eval_item(
    expected_doc_ids: list[str],
    retrieved_ids: list[str],
    expected_keywords: list[str],
    answer: str,
    generate_answers: bool = True,
) -> tuple[bool, bool]:
    """Deterministically score a single eval item for retrieval recall & keyword pass."""
    doc_hit = bool(set(expected_doc_ids) & set(retrieved_ids)) if expected_doc_ids else bool(retrieved_ids)
    if not generate_answers or not expected_keywords:
        return doc_hit, True
    lower_ans = (answer or "").lower()
    kw_pass = any(str(kw).lower() in lower_ans for kw in expected_keywords)
    return doc_hit, kw_pass


def run_eval_suite(
    uid: str = "demo-user",
    chat_model: str | None = None,
    retrieve_only: bool = False,
    max_questions: int = 12,
) -> dict[str, Any]:
    """Run the RAG evaluation suite against the live DB and selected Ollama model."""
    target_model = (chat_model or cfg.ollama_chat_model).strip()
    questions = load_eval_questions()[:max_questions]
    results: list[dict[str, Any]] = []
    retrieval_hits = 0
    keyword_passes = 0
    latencies: list[int] = []
    speeds: list[float] = []
    total_tokens = 0
    started_run = time.perf_counter()

    for item in questions:
        q_text = item["question"]
        q_t0 = time.perf_counter()
        hits, tel = retrieve_with_telemetry(uid, q_text, top_k=max(cfg.top_k, 5))
        retrieved_ids = [h.get("doc_id") or h.get("item_id") for h in hits]
        expected_ids = item.get("expected_doc_ids") or []
        expected_kws = item.get("expected_keywords") or []

        answer = ""
        tok_per_sec = None
        item_tokens = int(tel.get("embed_tokens") or 0)
        if not retrieve_only:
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
            answer, chat_meta = ollama_chat_with_meta(messages, model=target_model)
            tok_per_sec = chat_meta.get("tokens_per_sec")
            if tok_per_sec is not None:
                speeds.append(tok_per_sec)
            item_tokens += int(chat_meta.get("total_tokens") or 0)

        item_latency = int((time.perf_counter() - q_t0) * 1000)
        latencies.append(item_latency)
        total_tokens += item_tokens

        doc_hit, kw_pass = score_eval_item(
            expected_doc_ids=expected_ids,
            retrieved_ids=retrieved_ids,
            expected_keywords=expected_kws,
            answer=answer,
            generate_answers=not retrieve_only,
        )
        if doc_hit:
            retrieval_hits += 1
        if kw_pass:
            keyword_passes += 1

        results.append(
            {
                "id": item.get("id"),
                "category": item.get("category", "general"),
                "question": q_text,
                "is_edge_case": bool(item.get("is_edge_case", False)),
                "doc_hit": doc_hit,
                "keyword_pass": kw_pass,
                "expected_doc_ids": expected_ids,
                "retrieved_doc_ids": retrieved_ids,
                "top_citations": [h["citation"] for h in hits[:3]],
                "latency_ms": item_latency,
                "tokens_per_sec": tok_per_sec,
                "total_tokens": item_tokens,
                "answer": answer,
            }
        )

    n = len(questions)
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run_id = f"eval-{int(time.time())}"
    summary = {
        "run_id": run_id,
        "timestamp": ts,
        "chat_model": target_model,
        "embed_model": cfg.ollama_embed_model,
        "retrieve_only": retrieve_only,
        "total_questions": n,
        "retrieval_hit_rate": round(retrieval_hits / n, 3) if n else 0.0,
        "keyword_pass_rate": round(keyword_passes / n, 3) if n else 0.0,
        "avg_latency_ms": round(sum(latencies) / len(latencies)) if latencies else 0,
        "avg_tokens_per_sec": round(sum(speeds) / len(speeds), 1) if speeds else None,
        "total_tokens": total_tokens,
        "total_run_ms": int((time.perf_counter() - started_run) * 1000),
        "pgvector_enabled": db.PGVECTOR_ENABLED,
        "results": results,
    }

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LATEST_REPORT_PATH.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    history = load_eval_history()
    history.append({k: v for k, v in summary.items() if k != "results"})
    _save_eval_history(history)
    return summary

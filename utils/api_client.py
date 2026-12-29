"""HTTP and SSE client connecting the Streamlit UI to the FastAPI backend."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from typing import Any

import requests

DEFAULT_API_BASE = os.getenv("AI_ADVISORS_API_URL", "http://localhost:8000").rstrip("/")


def _headers(user_id: str) -> dict[str, str]:
    return {"X-User-Id": (user_id or "demo-user").strip()}


def get_health(api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.get(f"{api_base}/health", timeout=4)
    r.raise_for_status()
    return r.json()


def get_models(api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.get(f"{api_base}/api/models", timeout=4)
    r.raise_for_status()
    return r.json()


def list_conversations(user_id: str, api_base: str = DEFAULT_API_BASE) -> list[dict[str, Any]]:
    r = requests.get(f"{api_base}/api/conversations", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def get_conversation(cid: int, user_id: str, api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.get(f"{api_base}/api/conversations/{cid}", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def stream_chat(
    assistant: str,
    message: str,
    conversation_id: int | None,
    user_id: str,
    api_base: str = DEFAULT_API_BASE,
    system_prompt: str | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield parsed SSE JSON events from POST /api/chat/stream."""
    payload: dict[str, Any] = {
        "assistant": assistant,
        "message": message,
        "conversation_id": conversation_id,
    }
    if system_prompt and system_prompt.strip():
        payload["system_prompt"] = system_prompt.strip()
    with requests.post(
        f"{api_base}/api/chat/stream",
        headers=_headers(user_id),
        json=payload,
        stream=True,
        timeout=(10, 600),
    ) as resp:
        if not resp.ok:
            detail = resp.text
            try:
                detail = resp.json().get("detail", detail)
            except ValueError:
                pass
            raise RuntimeError(f"API error ({resp.status_code}): {detail}")
        for raw_line in resp.iter_lines(decode_unicode=True):
            if not raw_line or not raw_line.startswith("data: "):
                continue
            yield json.loads(raw_line[6:])


def list_documents(user_id: str, api_base: str = DEFAULT_API_BASE) -> list[dict[str, Any]]:
    r = requests.get(f"{api_base}/api/documents", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def get_parsed_document(doc_id: int, user_id: str, api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.get(f"{api_base}/api/documents/{doc_id}/parsed", headers=_headers(user_id), timeout=20)
    r.raise_for_status()
    return r.json()


def list_knowledge(user_id: str, api_base: str = DEFAULT_API_BASE) -> list[dict[str, Any]]:
    r = requests.get(f"{api_base}/api/knowledge", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def get_knowledge_doc(doc_id: str, user_id: str, api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.get(f"{api_base}/api/knowledge/{doc_id}", headers=_headers(user_id), timeout=20)
    r.raise_for_status()
    return r.json()


def stream_upload_document(
    filename: str,
    file_bytes: bytes,
    content_type: str,
    user_id: str,
    api_base: str = DEFAULT_API_BASE,
) -> Iterator[dict[str, Any]]:
    """Yield live SSE ingestion events from POST /api/documents/upload/stream."""
    files = {"file": (filename, file_bytes, content_type or "application/pdf")}
    with requests.post(
        f"{api_base}/api/documents/upload/stream",
        headers=_headers(user_id),
        files=files,
        stream=True,
        timeout=(10, 600),
    ) as resp:
        if not resp.ok:
            detail = resp.text
            try:
                detail = resp.json().get("detail", detail)
            except ValueError:
                pass
            raise RuntimeError(f"Upload failed ({resp.status_code}): {detail}")
        for raw_line in resp.iter_lines(decode_unicode=True):
            if not raw_line or not raw_line.startswith("data: "):
                continue
            yield json.loads(raw_line[6:])


def list_tasks(user_id: str, api_base: str = DEFAULT_API_BASE) -> list[dict[str, Any]]:
    r = requests.get(f"{api_base}/api/tasks", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def get_task_alerts(user_id: str, api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.get(f"{api_base}/api/tasks/alerts", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def create_task(
    title: str,
    user_id: str,
    description: str | None = None,
    due_date: str | None = None,
    api_base: str = DEFAULT_API_BASE,
) -> dict[str, Any]:
    r = requests.post(
        f"{api_base}/api/tasks",
        headers=_headers(user_id),
        json={"title": title, "description": description, "due_date": due_date},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def create_tasks_bulk(
    tasks: list[dict[str, Any]], user_id: str, api_base: str = DEFAULT_API_BASE
) -> dict[str, Any]:
    r = requests.post(
        f"{api_base}/api/tasks/bulk",
        headers=_headers(user_id),
        json={"tasks": tasks},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def complete_task(task_id: int, user_id: str, api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.patch(f"{api_base}/api/tasks/{task_id}/complete", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def delete_task(task_id: int, user_id: str, api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.delete(f"{api_base}/api/tasks/{task_id}", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def list_memories(user_id: str, api_base: str = DEFAULT_API_BASE) -> list[dict[str, Any]]:
    r = requests.get(f"{api_base}/api/memories", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def create_memory(
    fact: str, user_id: str, category: str = "general", api_base: str = DEFAULT_API_BASE
) -> dict[str, Any]:
    r = requests.post(
        f"{api_base}/api/memories",
        headers=_headers(user_id),
        json={"fact": fact, "category": category},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def delete_memory(memory_id: int, user_id: str, api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.delete(f"{api_base}/api/memories/{memory_id}", headers=_headers(user_id), timeout=10)
    r.raise_for_status()
    return r.json()


def get_eval_overview(api_base: str = DEFAULT_API_BASE) -> dict[str, Any]:
    r = requests.get(f"{api_base}/api/eval", timeout=10)
    r.raise_for_status()
    return r.json()


def run_eval(
    chat_model: str,
    retrieve_only: bool,
    max_questions: int,
    user_id: str,
    api_base: str = DEFAULT_API_BASE,
) -> dict[str, Any]:
    r = requests.post(
        f"{api_base}/api/eval/run",
        headers=_headers(user_id),
        json={
            "chat_model": chat_model,
            "retrieve_only": retrieve_only,
            "max_questions": max_questions,
        },
        timeout=600,
    )
    r.raise_for_status()
    return r.json()

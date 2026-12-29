"""Streamlit AppTest suite for the multipage AI Advisors Lab interface."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

try:
    import pytest
    streamlit = pytest.importorskip("streamlit")
except ImportError:  # pragma: no cover - direct Python runner without pytest
    import streamlit  # noqa: F401

from streamlit.testing.v1 import AppTest  # noqa: E402

APP_FILE = str(Path(__file__).resolve().parents[1] / "streamlit_app.py")


FAKE_HEALTH = {
    "api": "ok",
    "postgresql": True,
    "pgvector": False,
    "ollama": True,
    "ocr": {"available": False, "engine": None},
    "chat_model": "qwen2.5:3b",
    "embedding_model": "nomic-embed-text",
}
FAKE_MODELS = {
    "active_chat_model": "qwen2.5:3b",
    "active_embed_model": "nomic-embed-text",
    "pulled_models": [{"name": "qwen2.5:3b", "parameter_size": "3B", "size_mb": 1900.0}],
}
FAKE_EVAL = {
    "latest": {
        "retrieval_hit_rate": 0.917,
        "keyword_pass_rate": 0.833,
        "avg_latency_ms": 1400,
        "avg_tokens_per_sec": 42.1,
        "total_tokens": 1200,
        "chat_model": "qwen2.5:3b",
        "results": [
            {
                "id": "q-wy-fee-01",
                "is_edge_case": False,
                "doc_hit": True,
                "keyword_pass": True,
                "expected_doc_ids": ["wy-llc-formation-articles"],
                "retrieved_doc_ids": ["wy-llc-formation-articles"],
                "latency_ms": 1200,
            }
        ],
    },
    "history": [
        {
            "timestamp": "2026-12-28T09:00:00Z",
            "chat_model": "qwen2.5:3b",
            "retrieve_only": False,
            "retrieval_hit_rate": 0.917,
            "keyword_pass_rate": 0.833,
            "avg_latency_ms": 1400,
            "avg_tokens_per_sec": 42.1,
            "total_tokens": 1200,
        }
    ],
    "pgvector_enabled": False,
}


def test_streamlit_entrypoint_and_all_pages_render_cleanly():
    with (
        patch("utils.api_client.get_health", return_value=FAKE_HEALTH),
        patch("utils.api_client.get_models", return_value=FAKE_MODELS),
        patch("utils.api_client.list_conversations", return_value=[]),
        patch("utils.api_client.list_documents", return_value=[]),
        patch("utils.api_client.list_knowledge", return_value=[]),
        patch("utils.api_client.get_task_alerts", return_value={"counts": {}, "proactive_reminders": []}),
        patch("utils.api_client.list_tasks", return_value=[]),
        patch("utils.api_client.list_memories", return_value=[]),
        patch("utils.api_client.get_eval_overview", return_value=FAKE_EVAL),
    ):
        at = AppTest.from_file(APP_FILE, default_timeout=10).run()
        assert not at.exception
        assert at.title[0].value == "Advisors chat"

        # Switch to Documents & knowledge
        at.switch_page("app_pages/documents.py").run()
        assert not at.exception
        assert at.title[0].value == "Documents & knowledge"

        # Switch to Tasks & memory
        at.switch_page("app_pages/tasks.py").run()
        assert not at.exception
        assert at.title[0].value == "Tasks & memory"

        # Switch to RAG evaluation
        at.switch_page("app_pages/evaluation.py").run()
        assert not at.exception
        assert at.title[0].value == "RAG evaluation"
        assert at.metric[0].value == "91.7%"

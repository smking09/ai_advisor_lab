"""Streamlit multipage entrypoint for AI Advisors Lab."""

import streamlit as st

from utils.api_client import DEFAULT_API_BASE, get_health, get_models

if "api_base" not in st.session_state:
    st.session_state.api_base = DEFAULT_API_BASE
if "user_id" not in st.session_state:
    st.session_state.user_id = "demo-user"
if "assistant_role" not in st.session_state:
    st.session_state.assistant_role = "lawyer"
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = None
if "messages" not in st.session_state:
    st.session_state.messages = []
if "retry_last" not in st.session_state:
    st.session_state.retry_last = False

with st.sidebar:
    st.markdown("**AI Advisors Lab**")
    st.caption("Local research PoC — not legal advice")
    st.text_input("Backend API URL", key="api_base")
    st.text_input("Workspace user ID", key="user_id")

    st.divider()
    st.caption("System status")
    try:
        health = get_health(st.session_state.api_base)
        models_info = get_models(st.session_state.api_base)
        pg_ok = bool(health.get("postgresql"))
        vec_ok = bool(health.get("pgvector"))
        ocr_ok = bool((health.get("ocr") or {}).get("available"))
        ollama_ok = bool(health.get("ollama"))
        st.markdown(
            f"- **PostgreSQL:** {'Connected' if pg_ok else 'Offline'}\n"
            f"- **pgvector:** {'Enabled' if vec_ok else 'JSONB fallback'}\n"
            f"- **OCR:** {'Ready' if ocr_ok else 'Missing binary'}\n"
            f"- **Ollama:** {'Online' if ollama_ok else 'Offline'}\n"
            f"- **Chat model:** `{health.get('chat_model', '?')}`\n"
            f"- **Embed model:** `{health.get('embedding_model', '?')}`"
        )
        pulled = models_info.get("pulled_models") or []
        if pulled:
            with st.expander(f"Pulled models ({len(pulled)})"):
                for m in pulled:
                    st.caption(
                        f"**{m.get('name')}** · {m.get('parameter_size') or '?'} · "
                        f"{m.get('size_mb', 0)} MB"
                    )
    except Exception:
        st.warning(
            "FastAPI backend is unreachable. Start it with `uvicorn main:app --port 8000`.",
            title="Backend offline",
        )

page = st.navigation(
    [
        st.Page(
            "app_pages/advisors.py",
            title="Advisors chat",
            icon=":material/chat:",
            help=(
                "Ask AI Startup Lawyer, AI Cofounder, or AI PA grounded questions. "
                "View live pipeline traces, citations, telemetry, and one-click handoffs."
            ),
        ),
        st.Page(
            "app_pages/documents.py",
            title="Documents & knowledge",
            icon=":material/menu_book:",
            help=(
                "Upload law or IRS PDFs with live OCR/embedding progress, inspect cleanly "
                "phrased Markdown, and browse the Wyoming LLC and IRS knowledge base."
            ),
        ),
        st.Page(
            "app_pages/tasks.py",
            title="Tasks & memory",
            icon=":material/task_alt:",
            help=(
                "Track compliance deadlines with overdue and due-soon alerts, review "
                "proactive Wyoming/IRS reminders, and manage saved founder memories."
            ),
        ),
        st.Page(
            "app_pages/evaluation.py",
            title="RAG evaluation",
            icon=":material/analytics:",
            help=(
                "Run and compare retrieval recall, keyword pass rates, latency, and "
                "throughput across locally pulled Ollama chat models."
            ),
        ),
    ],
    position="top",
)

st.title(page.title, icon=page.icon)
page.run()

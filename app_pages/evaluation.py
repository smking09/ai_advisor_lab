"""RAG evaluation & Ollama model comparison page."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from utils.api_client import get_eval_overview, get_models, run_eval

api_base = st.session_state.api_base
user_id = st.session_state.user_id

st.caption("Benchmark retrieval recall, keyword accuracy, latency, and throughput across Ollama models.")

try:
    models_data = get_models(api_base)
    pulled = [m["name"] for m in (models_data.get("pulled_models") or []) if m.get("name")]
    model_options = list(dict.fromkeys([models_data.get("active_chat_model"), *pulled]))
    model_options = [m for m in model_options if m] or ["qwen2.5:3b"]
except Exception:
    model_options = ["qwen2.5:3b"]

with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="bottom"):
        chosen_model = st.selectbox("Chat model", model_options, key="eval_model_select")
        max_q = st.number_input("Max questions", min_value=1, max_value=50, value=12, key="eval_max_q")
        retrieve_only = st.checkbox("Retrieve only (fast, skip LLM)", value=False, key="eval_retrieve_only")
        if st.button("Run eval & record", icon=":material/play_arrow:", type="primary"):
            with st.spinner(f"Running evaluation with {chosen_model}..."):
                try:
                    res = run_eval(
                        chat_model=chosen_model,
                        retrieve_only=retrieve_only,
                        max_questions=int(max_q),
                        user_id=user_id,
                        api_base=api_base,
                    )
                    st.success(
                        f"Completed {res['total_questions']} questions: "
                        f"{res['retrieval_hit_rate']:.1%} recall, {res['keyword_pass_rate']:.1%} keyword pass."
                    )
                except Exception as exc:
                    st.error(f"Eval failed: {exc}")

try:
    overview = get_eval_overview(api_base)
except Exception as exc:
    st.error(f"Could not load eval overview: {exc}")
    overview = {"latest": None, "history": [], "question_count": 0}

latest = overview.get("latest")
k1, k2, k3, k4 = st.columns(4)
k1.metric(
    "Retrieval hit rate",
    f"{latest['retrieval_hit_rate']:.1%}" if latest else "--",
    border=True,
    height="stretch",
)
k2.metric(
    "Keyword pass rate",
    f"{latest['keyword_pass_rate']:.1%}" if latest else "--",
    border=True,
    height="stretch",
)
k3.metric(
    "Avg latency",
    f"{latest['avg_latency_ms'] / 1000:.2f}s" if latest and latest.get("avg_latency_ms") else "--",
    border=True,
    height="stretch",
)
k4.metric(
    "Vector index",
    "pgvector" if overview.get("pgvector_enabled") else "JSONB fallback",
    border=True,
    height="stretch",
)

history = overview.get("history") or []
if history:
    st.subheader("Model comparison history", icon=":material/compare:")
    hist_df = pd.DataFrame(
        [
            {
                "Timestamp": r.get("timestamp", ""),
                "Model": r.get("chat_model", ""),
                "Mode": "Retrieve only" if r.get("retrieve_only") else "Full RAG",
                "Recall %": round(float(r.get("retrieval_hit_rate", 0)) * 100, 1),
                "Keyword %": round(float(r.get("keyword_pass_rate", 0)) * 100, 1),
                "Avg latency (s)": round(float(r.get("avg_latency_ms") or 0) / 1000, 2),
                "Speed (tok/s)": r.get("avg_tokens_per_sec"),
                "Total tokens": r.get("total_tokens"),
            }
            for r in history
        ]
    )
    st.dataframe(
        hist_df,
        alt="Historical RAG evaluation runs comparing recall, keyword pass rate, latency, and token throughput across models",
    )

results = (latest or {}).get("results") or []
if results:
    st.subheader("Per-question breakdown", icon=":material/fact_check:")
    res_df = pd.DataFrame(
        [
            {
                "ID": r.get("id"),
                "Edge case": bool(r.get("is_edge_case")),
                "Recall": "HIT" if r.get("doc_hit") else "MISS",
                "Keyword": "PASS" if r.get("keyword_pass") else "CHECK",
                "Expected docs": ", ".join(r.get("expected_doc_ids") or []),
                "Retrieved docs": ", ".join((r.get("retrieved_doc_ids") or [])[:3]),
                "Latency (s)": round(float(r.get("latency_ms") or 0) / 1000, 2),
            }
            for r in results
        ]
    )
    st.dataframe(
        res_df,
        alt="Per-question RAG evaluation results showing retrieval hits, keyword pass status, and latency",
    )

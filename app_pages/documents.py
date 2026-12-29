"""Documents & knowledge page: PDF upload with live progress, clean phrasing viewer, and Wyoming/IRS corpus."""

from __future__ import annotations

import streamlit as st

from utils.api_client import (
    get_knowledge_doc,
    get_parsed_document,
    list_documents,
    list_knowledge,
    stream_upload_document,
)

api_base = st.session_state.api_base
user_id = st.session_state.user_id

st.caption("Upload law or IRS PDFs to extract clean multi-column phrasing, tables, footnotes, and citations.")

with st.container(border=True):
    st.markdown("**Upload a law or tax PDF / TXT / MD**")
    uploaded = st.file_uploader(
        "Choose a PDF, TXT, or MD document",
        type=["pdf", "txt", "md"],
        key="doc_uploader",
    )
    if uploaded is not None:
        if st.button("Parse & embed document", icon=":material/upload_file:", type="primary"):
            progress = st.progress(0, text=f"Starting upload for {uploaded.name}...")
            status_box = st.status(f":shimmer[Processing {uploaded.name}...]", type="compact")
            final_evt = None
            try:
                for evt in stream_upload_document(
                    filename=uploaded.name,
                    file_bytes=uploaded.getvalue(),
                    content_type=uploaded.type or "application/pdf",
                    user_id=user_id,
                    api_base=api_base,
                ):
                    if evt.get("done"):
                        final_evt = evt
                        progress.progress(100, text="Upload complete")
                    else:
                        total = evt.get("chunks_total") or 0
                        done = evt.get("chunks_done") or 0
                        pct = min(95, int((done / total) * 85) + 10) if total else 15
                        progress.progress(pct, text=evt.get("label", evt.get("stage", "Working...")))
                        status_box.write(
                            f"- {evt.get('label')} "
                            f"({evt.get('elapsed_ms', 0)}ms"
                            + (f", {evt['embed_tokens']} tokens" if evt.get("embed_tokens") else "")
                            + ")"
                        )
                if final_evt:
                    tel = final_evt.get("telemetry") or {}
                    status_box.update(
                        label=f"Loaded #{final_evt['document_id']}: {final_evt['chunks']} chunks ({tel.get('total_ms', 0)}ms)",
                        state="complete",
                    )
                    st.success(
                        f"Indexed {final_evt['chunks']} chunks using `{tel.get('embed_model')}` "
                        f"({tel.get('embed_tokens', 0)} tokens)."
                    )
                    st.session_state["selected_uploaded_doc_id"] = final_evt["document_id"]
            except Exception as exc:
                status_box.update(label="Upload failed", state="error")
                st.error(str(exc))

tab_uploaded, tab_knowledge = st.tabs(["Uploaded documents", "Wyoming + IRS knowledge base"])

with tab_uploaded:
    try:
        docs = list_documents(user_id, api_base)
    except Exception as exc:
        st.error(f"Could not load documents: {exc}")
        docs = []

    if not docs:
        st.info("No PDFs uploaded yet. Upload a document above to inspect its cleanly phrased text.")
    else:
        doc_options = {
            f"#{d['id']} — {d['filename']} ({(d.get('metadata') or {}).get('pages', '?')} pages)": d["id"]
            for d in docs
        }
        chosen_label = st.selectbox("Select an uploaded document", list(doc_options.keys()), key="uploaded_doc_select")
        if chosen_label:
            did = doc_options[chosen_label]
            parsed = get_parsed_document(did, user_id, api_base)
            meta = parsed.get("metadata") or {}
            cols = st.columns(4)
            cols[0].metric("Pages", str(meta.get("pages", "?")), border=True, height="stretch")
            cols[1].metric("Bulletin", str(meta.get("bulletin_no") or "N/A"), border=True, height="stretch")
            cols[2].metric("Bulletin date", str(meta.get("bulletin_date") or "N/A"), border=True, height="stretch")
            cols[3].metric("OCR used", "Yes" if meta.get("ocr_used") else "No", border=True, height="stretch")

            with st.container(border=True):
                st.markdown(parsed.get("parsed_markdown") or "No parsed text stored.")

with tab_knowledge:
    try:
        kdocs = list_knowledge(user_id, api_base)
    except Exception as exc:
        st.error(f"Could not load knowledge base: {exc}")
        kdocs = []

    if not kdocs:
        st.info("No global Wyoming/IRS documents found. Run `scripts/run_wyoming_irs_pipeline.py --step all` first.")
    else:
        k_options = {f"{k['title']} ({k['jurisdiction']} · {k['chunks']} chunks)": k["doc_id"] for k in kdocs}
        chosen_k = st.selectbox("Select a Wyoming / IRS knowledge document", list(k_options.keys()), key="kdoc_select")
        if chosen_k:
            kdoc = get_knowledge_doc(k_options[chosen_k], user_id, api_base)
            st.caption(f"Jurisdiction: {kdoc.get('jurisdiction')} · Topic: {kdoc.get('topic')}")
            if urls := kdoc.get("source_urls"):
                for u in urls:
                    st.markdown(f"- [{u}]({u})")
            with st.container(border=True):
                st.markdown(kdoc.get("content") or "")

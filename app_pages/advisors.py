"""Advisors chat page: AI Startup Lawyer, AI Cofounder, and AI PA."""

from __future__ import annotations

import uuid
from datetime import datetime

import streamlit as st

from utils.api_client import (
    create_memory,
    create_task,
    create_tasks_bulk,
    get_conversation,
    get_knowledge_doc,
    get_parsed_document,
    list_conversations,
    stream_chat,
)

ASSISTANT_META = {
    "lawyer": (
        ":material/gavel: Lawyer",
        "AI Startup Lawyer provides general business formation and tax information only — not licensed legal advice.",
    ),
    "cofounder": (
        ":material/rocket_launch: Cofounder",
        "AI Cofounder helps with business planning, operations, financial assumptions, and growth.",
    ),
    "pa": (
        ":material/checklist: AI PA",
        "AI PA manages your live PostgreSQL tasks, due dates, and compliance reminders.",
    ),
}

SUGGESTIONS = {
    ":material/gavel: Wyoming LLC + EIN setup": (
        "What must I file to form a Wyoming LLC, keep it in good standing, and get an IRS EIN?"
    ),
    ":material/receipt_long: Discounted meals (§ 274(o))": (
        "Under Notice 2026-72, when are discounted employee meals disallowed under section 274(o)?"
    ),
    ":material/badge: Foreign-owned SMLLC Form 5472": (
        "I am a non-U.S. resident who formed a single-member Wyoming LLC with no employees. Do I need an EIN and Form 5472?"
    ),
}


@st.dialog("Trust & Verify Citation Inspector", width="large")
def show_citation_dialog(cite: dict) -> None:
    is_auth = cite.get("is_authoritative", True)
    badge_label = "Authoritative law / guidance" if is_auth else "Non-authoritative synopsis / index"
    st.badge(badge_label, color="green" if is_auth else "orange")
    st.markdown(f"**Citation:** {cite.get('citation', 'Unknown')}")

    meta_parts = [f"Path: {cite.get('section_path') or cite.get('filename', '?')}"]
    if cite.get("pdf_page"):
        meta_parts.append(f"PDF p. {cite['pdf_page']}")
    if cite.get("irb_page"):
        meta_parts.append(f"IRB p. {cite['irb_page']}")
    if cite.get("doc_date"):
        meta_parts.append(f"Date: {cite['doc_date']}")
    if cite.get("score") is not None:
        meta_parts.append(f"Similarity: {float(cite['score']):.3f}")
    st.caption(" · ".join(meta_parts))

    if urls := cite.get("source_urls"):
        for u in urls:
            st.markdown(f"- [{u}]({u})")

    st.markdown("**Verified source excerpt**")
    st.text(cite.get("excerpt", ""))

    api_base = st.session_state.api_base
    user_id = st.session_state.user_id
    if cite.get("document_id"):
        if st.button("Load cleanly phrased PDF", icon=":material/article:", key="dlg_load_pdf"):
            doc = get_parsed_document(int(cite["document_id"]), user_id, api_base)
            st.markdown(doc.get("parsed_markdown") or "No parsed text stored.")
    elif cite.get("doc_id"):
        if st.button("Load full knowledge document", icon=":material/menu_book:", key="dlg_load_kdoc"):
            doc = get_knowledge_doc(str(cite["doc_id"]), user_id, api_base)
            st.markdown(doc.get("content") or "")


def _render_telemetry(tel: dict | None) -> None:
    if not tel:
        return
    dates = ", ".join(tel.get("doc_dates") or []) or "None tagged"
    speed = f" ({tel['tokens_per_sec']} tok/s)" if tel.get("tokens_per_sec") else ""
    ttft = f", TTFT {tel['ttft_ms']}ms" if tel.get("ttft_ms") is not None else ""
    st.caption(
        f"Models: `{tel.get('chat_model', '?')}` + `{tel.get('embed_model', '?')}` · "
        f"Time: {(tel.get('total_ms', 0) / 1000):.2f}s "
        f"(Embed {tel.get('embed_ms', 0)}ms, Search {tel.get('search_ms', 0)}ms{ttft}) · "
        f"Tokens: {tel.get('prompt_tokens', 0)} in + {tel.get('completion_tokens', 0)} out + "
        f"{tel.get('embed_tokens', 0)} embed = {tel.get('total_tokens', 0)}{speed} · "
        f"Chunks: {tel.get('chunks_matched', 0)}/{tel.get('chunks_scanned', 0)} · "
        f"Source dates: {dates}"
    )


def _render_message_extras(msg: dict, msg_id: str) -> None:
    api_base = st.session_state.api_base
    user_id = st.session_state.user_id

    _render_telemetry(msg.get("telemetry"))

    cites = msg.get("citations") or []
    if cites:
        st.caption("Citations (click to verify source & page)")
        with st.container(horizontal=True):
            for c in cites:
                idx = c.get("index", "?")
                short_cite = str(c.get("citation") or c.get("filename") or "")[:44]
                icon = ":material/verified:" if c.get("is_authoritative", True) else ":material/info:"
                if st.button(f"[{idx}] {short_cite}", icon=icon, key=f"cite_{msg_id}_{idx}"):
                    show_citation_dialog(c)

    tasks = msg.get("suggested_tasks") or []
    if tasks:
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"**Suggested PA compliance tasks ({len(tasks)})**")
                if st.button(
                    "Add all to PA",
                    icon=":material/playlist_add:",
                    type="primary",
                    key=f"handoff_all_{msg_id}",
                ):
                    create_tasks_bulk(
                        [
                            {
                                "title": t["title"],
                                "description": t.get("description"),
                                "due_date": t.get("due_date"),
                            }
                            for t in tasks
                        ],
                        user_id,
                        api_base,
                    )
                    st.success(f"Added {len(tasks)} tasks to PA.")

            for t_idx, t in enumerate(tasks):
                with st.container(horizontal=True, vertical_alignment="center"):
                    due_note = f" (Due: {t['due_date']})" if t.get("due_date") else ""
                    src_note = f" — {t['source_citation']}" if t.get("source_citation") else ""
                    st.markdown(f"- **{t['title']}**{due_note}{src_note}")
                    if st.button("Add", icon=":material/add_task:", key=f"handoff_one_{msg_id}_{t_idx}"):
                        create_task(
                            t["title"],
                            user_id,
                            description=t.get("description"),
                            due_date=t.get("due_date"),
                            api_base=api_base,
                        )
                        st.success("Added task to PA.")

    mems = msg.get("suggested_memories") or []
    if mems:
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"**Smart auto-memory ({len(mems)} detected facts)**")
                if st.button("Save all facts", icon=":material/bookmark_add:", key=f"mem_all_{msg_id}"):
                    for m in mems:
                        create_memory(m["fact"], user_id, m.get("category", "general"), api_base)
                    st.success("Saved all detected facts to memory.")

            for m_idx, m in enumerate(mems):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"- **{m['fact']}** ({m.get('category', 'general')})")
                    if st.button("Save", icon=":material/bookmark:", key=f"mem_one_{msg_id}_{m_idx}"):
                        create_memory(m["fact"], user_id, m.get("category", "general"), api_base)
                        st.success("Saved to memory.")


def _new_chat() -> None:
    st.session_state.conversation_id = None
    st.session_state.messages = []


def _load_convo(cid: int) -> None:
    try:
        data = get_conversation(cid, st.session_state.user_id, st.session_state.api_base)
        st.session_state.conversation_id = data["id"]
        st.session_state.assistant_role = data["assistant"]
        loaded = []
        for m in data.get("messages") or []:
            loaded.append(
                {
                    "id": uuid.uuid4().hex,
                    "role": m["role"],
                    "content": m["content"],
                    "citations": m.get("citations") or [],
                    "suggested_tasks": m.get("suggested_tasks") or [],
                    "suggested_memories": m.get("suggested_memories") or [],
                    "telemetry": m.get("telemetry"),
                }
            )
        st.session_state.messages = loaded
    except Exception as e:
        st.error(f"Could not load conversation: {e}")


# Top role selector & new chat button
label_to_role = {v[0]: k for k, v in ASSISTANT_META.items()}
role_to_label = {k: v[0] for k, v in ASSISTANT_META.items()}

with st.container(horizontal=True, vertical_alignment="bottom"):
    selected_label = st.segmented_control(
        "Active advisor",
        options=list(label_to_role.keys()),
        default=role_to_label[st.session_state.assistant_role],
        key="advisor_selector",
    )
    if selected_label and label_to_role[selected_label] != st.session_state.assistant_role:
        st.session_state.assistant_role = label_to_role[selected_label]
        _new_chat()
        st.rerun()
    st.button("New chat", icon=":material/edit_square:", on_click=_new_chat)

st.caption(ASSISTANT_META[st.session_state.assistant_role][1])

custom_system_prompt = ""
with st.expander("Optional editable system instructions", on_change="rerun") as sys_exp:
    if sys_exp.open:
        custom_system_prompt = st.text_area(
            "System instructions override (leave blank to use default advisor prompt)",
            placeholder="e.g. Answer in 3 concise bullet points for a first-time founder.",
            key="custom_system_prompt",
        )

with st.sidebar:
    st.divider()
    st.caption("Recent conversations")
    try:
        convos = list_conversations(st.session_state.user_id, st.session_state.api_base)
        with st.container(gap=None):
            for c in convos[:10]:
                label = f"[{c['assistant']}] {(c.get('title') or 'Untitled')[:34]}"
                st.button(
                    label,
                    type="tertiary",
                    wrap=False,
                    key=f"recent_{c['id']}",
                    on_click=_load_convo,
                    args=(c["id"],),
                )
    except Exception:
        st.caption("Connect backend to view recent chats.")

# Render message history
history = st.session_state.messages
for msg in history:
    with st.chat_message(msg["role"]):
        if steps := msg.get("steps"):
            dur = msg.get("duration_s", 0)
            with st.status(f"Processed in {dur:.1f}s", type="compact", state="complete"):
                for step in steps:
                    with st.status(step["label"], type="step", state="complete"):
                        if step.get("timestamp"):
                            st.caption(step["timestamp"])
        st.markdown(msg["content"])
        if msg["role"] == "assistant":
            _render_message_extras(msg, msg["id"])

# Prompt input + suggestion chips when empty
prompt = st.chat_input(
    "Ask about your uploaded law PDF, Wyoming LLC formation, IRS EIN/Form SS-4, or PA tasks",
    submit_mode="stop",
)

if not history:
    suggestions_slot = st.empty()
    picked = suggestions_slot.pills(
        "Try asking:",
        list(SUGGESTIONS.keys()),
        label_visibility="collapsed",
        key="start_suggestions",
    )
    if picked:
        prompt = SUGGESTIONS[picked]
    if prompt:
        suggestions_slot.empty()

if prompt:
    user_msg = {"id": uuid.uuid4().hex, "role": "user", "content": prompt}
    st.session_state.messages.append(user_msg)
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        steps_recorded: list[dict] = []
        stream_state: dict = {"active_step": None, "final_payload": {}}
        started_ts = datetime.now()

        thinking = st.status(":shimmer[Searching knowledge & running guardrails...]", type="compact")

        def _token_stream():
            err_msg = None
            try:
                for evt in stream_chat(
                    assistant=st.session_state.assistant_role,
                    message=prompt,
                    conversation_id=st.session_state.conversation_id,
                    user_id=st.session_state.user_id,
                    api_base=st.session_state.api_base,
                    system_prompt=custom_system_prompt or st.session_state.get("custom_system_prompt"),
                ):
                    if evt.get("error"):
                        err_msg = evt["error"]
                        break
                    if evt.get("type") == "status":
                        if stream_state["active_step"] is not None:
                            stream_state["active_step"].update(state="complete")
                        step_info = {
                            "label": evt.get("label", evt.get("stage", "Working")),
                            "timestamp": evt.get("timestamp", ""),
                        }
                        steps_recorded.append(step_info)
                        step_box = thinking.status(step_info["label"], type="step")
                        if step_info["timestamp"]:
                            step_box.caption(step_info["timestamp"])
                        stream_state["active_step"] = step_box
                    elif evt.get("token"):
                        if stream_state["active_step"] is not None:
                            stream_state["active_step"].update(state="complete")
                            stream_state["active_step"] = None
                        yield evt["token"]
                    elif evt.get("done"):
                        stream_state["final_payload"] = evt
            except Exception as exc:
                err_msg = str(exc)

            if err_msg:
                if stream_state["active_step"] is not None:
                    stream_state["active_step"].update(state="error")
                thinking.update(label="Request failed", state="error")
                yield f"\n\n**Error:** {err_msg}"

        streamed_text = st.write_stream(_token_stream(), cursor=":primary[|]")
        elapsed_s = (datetime.now() - started_ts).total_seconds()
        final_payload = stream_state["final_payload"]

        if final_payload:
            thinking.update(label=f"Completed in {elapsed_s:.1f}s", state="complete")
            st.session_state.conversation_id = final_payload.get("conversation_id")
            if final_payload.get("replace_answer"):
                streamed_text = final_payload["replace_answer"]

            assistant_msg = {
                "id": uuid.uuid4().hex,
                "role": "assistant",
                "content": str(streamed_text),
                "citations": final_payload.get("citations") or [],
                "suggested_tasks": final_payload.get("suggested_tasks") or [],
                "suggested_memories": final_payload.get("suggested_memories") or [],
                "telemetry": final_payload.get("telemetry"),
                "steps": steps_recorded,
                "duration_s": elapsed_s,
            }
            st.session_state.messages.append(assistant_msg)
            st.rerun()

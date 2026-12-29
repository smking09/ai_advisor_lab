"""Tasks & memory page: PA compliance tasks, deadline alerts, proactive reminders, and founder memories."""

from __future__ import annotations

import streamlit as st

from utils.api_client import (
    complete_task,
    create_memory,
    create_task,
    delete_memory,
    delete_task,
    get_task_alerts,
    list_memories,
    list_tasks,
)

api_base = st.session_state.api_base
user_id = st.session_state.user_id

st.caption("Manage compliance deadlines, overdue alerts, memory-driven reminders, and saved founder facts.")

col_tasks, col_memories = st.columns([3, 2])

with col_tasks:
    st.subheader("PA compliance tasks & alerts", icon=":material/notifications_active:")
    try:
        alerts = get_task_alerts(user_id, api_base)
        tasks = list_tasks(user_id, api_base)
    except Exception as exc:
        st.error(f"Could not load tasks: {exc}")
        alerts = {"counts": {}, "proactive_reminders": []}
        tasks = []

    counts = alerts.get("counts") or {}
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Overdue", str(counts.get("overdue", 0)), border=True, height="stretch")
    m2.metric("Due soon", str(counts.get("due_soon", 0)), border=True, height="stretch")
    m3.metric("Upcoming", str(counts.get("upcoming", 0)), border=True, height="stretch")
    m4.metric("Proactive", str(counts.get("proactive", 0)), border=True, height="stretch")

    for idx, r in enumerate(alerts.get("proactive_reminders") or []):
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                due_txt = f" · Target due: `{r['due_date']}` ({r['days_until_due']}d)" if r.get("due_date") else ""
                st.markdown(f"**Proactive reminder:** {r['title']}{due_txt}")
                if st.button("Track", icon=":material/add_task:", type="primary", key=f"track_rem_{idx}"):
                    create_task(
                        r["title"],
                        user_id,
                        description=r.get("description"),
                        due_date=r.get("due_date"),
                        api_base=api_base,
                    )
                    st.rerun()
            if r.get("description"):
                st.caption(r["description"])

    with st.form("add_task_form", clear_on_submit=True):
        with st.container(horizontal=True, vertical_alignment="bottom"):
            new_title = st.text_input("New task title", placeholder="e.g. File Wyoming Annual Report")
            new_due = st.text_input("Due date (YYYY-MM-DD)", placeholder="2027-12-01")
            submitted = st.form_submit_button("Add task", icon=":material/add:", type="primary")
        if submitted and new_title.strip():
            create_task(new_title.strip(), user_id, due_date=new_due.strip() or None, api_base=api_base)
            st.rerun()

    if not tasks:
        st.info("No tasks yet. Add one above or hand off compliance tasks from the Advisors chat.")
    else:
        for t in tasks:
            lvl = t.get("alert_level", "none")
            with st.container(border=True):
                with st.container(horizontal=True, vertical_alignment="center"):
                    title_text = f"~~#{t['id']} {t['title']}~~" if t["status"] == "completed" else f"**#{t['id']} {t['title']}**"
                    st.markdown(title_text)
                    if lvl == "overdue":
                        st.badge(f"Overdue {abs(t['days_until_due'])}d", color="red")
                    elif lvl == "due_soon":
                        st.badge(f"Due in {t['days_until_due']}d", color="orange")
                    elif lvl == "upcoming":
                        st.badge(f"In {t['days_until_due']}d", color="blue")
                    elif lvl == "completed":
                        st.badge("Completed", color="green")

                    if t["status"] == "pending":
                        if st.button("", icon=":material/check:", key=f"done_task_{t['id']}"):
                            complete_task(t["id"], user_id, api_base)
                            st.rerun()
                    if st.button("", icon=":material/delete:", key=f"del_task_{t['id']}"):
                        delete_task(t["id"], user_id, api_base)
                        st.rerun()
                if t.get("due_date") or t.get("description"):
                    st.caption(
                        (f"Due: {t['due_date']} · " if t.get("due_date") else "")
                        + (t.get("description") or "")
                    )

with col_memories:
    st.subheader("Saved founder memories", icon=":material/bookmark:")
    with st.form("add_mem_form", clear_on_submit=True):
        mem_fact = st.text_input("Fact", placeholder="e.g. Entity type: Wyoming single-member LLC")
        mem_cat = st.selectbox("Category", ["entity", "compliance_date", "tax_status", "operations", "general"])
        mem_sub = st.form_submit_button("Save memory", icon=":material/bookmark_add:")
        if mem_sub and mem_fact.strip():
            create_memory(mem_fact.strip(), user_id, mem_cat, api_base)
            st.rerun()

    try:
        mems = list_memories(user_id, api_base)
    except Exception as exc:
        st.error(f"Could not load memories: {exc}")
        mems = []

    if not mems:
        st.info("No saved memories yet.")
    else:
        for m in mems:
            with st.container(border=True):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"**{m['fact']}**")
                    st.badge(m.get("category", "general"))
                    if st.button("", icon=":material/delete:", key=f"del_mem_{m['id']}"):
                        delete_memory(m["id"], user_id, api_base)
                        st.rerun()

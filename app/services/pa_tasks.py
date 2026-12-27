import re
from datetime import date, timedelta

from app.db import pool


def extract_due_date(text: str) -> tuple[str, str | None]:
    """Extract an explicit ISO date, 'today', or 'tomorrow' from task text."""
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if m:
        due = m.group(1)
        cleaned = re.sub(r"\b(by|on|due|for)?\s*" + re.escape(due) + r"\b", "", text, flags=re.I)
        return " ".join(cleaned.split()).strip(" .,-"), due
    if re.search(r"\btomorrow\b", text, flags=re.I):
        due = (date.today() + timedelta(days=1)).isoformat()
        cleaned = re.sub(r"\b(by|on|due|for)?\s*tomorrow\b", "", text, flags=re.I)
        return " ".join(cleaned.split()).strip(" .,-"), due
    if re.search(r"\btoday\b", text, flags=re.I):
        due = date.today().isoformat()
        cleaned = re.sub(r"\b(by|on|due|for)?\s*today\b", "", text, flags=re.I)
        return " ".join(cleaned.split()).strip(" .,-"), due
    return text.strip(), None


def create_pa_task(uid: str, msg: str) -> dict | None:
    lower = msg.strip().lower()
    prefixes = ("remind me to ", "add task ", "create task ", "add a task ", "task: ", "todo: ")
    raw_title = None
    for p in prefixes:
        if lower.startswith(p):
            raw_title = msg.strip()[len(p) :].strip()
            break
    if not raw_title:
        return None

    title, due_date = extract_due_date(raw_title)
    if not title:
        title = raw_title

    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "INSERT INTO tasks(user_id, title, description, due_date) VALUES(%s, %s, %s, %s) RETURNING id",
                (uid, title[:200], None, due_date),
            )
            tid = q.fetchone()[0]
        c.commit()

    return {"action": "create", "id": tid, "title": title[:200], "due_date": due_date, "status": "pending"}


def complete_pa_task(uid: str, msg: str) -> dict | None:
    lower = msg.strip().lower()
    triggers = ("mark ", "complete ", "finish ", "done with ", "i finished ", "i completed ")
    if not any(lower.startswith(t) for t in triggers):
        return None

    target = lower
    for phrase in (
        "mark ", "complete ", "finish ", "done with ", "i finished ", "i completed ",
        " as done", " as completed", " as complete", " task ", "task ", "#",
    ):
        target = target.replace(phrase, " ")
    target = " ".join(target.split()).strip(" .!?")
    if not target:
        return None

    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("SELECT id, title FROM tasks WHERE user_id=%s AND status='pending' ORDER BY id DESC", (uid,))
            pending = q.fetchall()

            match = None
            for tid, title in pending:
                if target.isdigit() and int(target) == tid:
                    match = (tid, title)
                    break
                if target in title.lower() or title.lower() in target:
                    match = (tid, title)
                    break

            if not match:
                return {"action": "complete", "success": False, "message": f"No pending task matched '{target}'."}

            task_id, task_title = match
            q.execute("UPDATE tasks SET status='completed' WHERE id=%s AND user_id=%s RETURNING id", (task_id, uid))
            updated = q.fetchone()
        c.commit()

    if not updated:
        return {"action": "complete", "success": False, "message": "Task could not be completed."}

    return {"action": "complete", "success": True, "task_id": task_id, "title": task_title, "status": "completed"}


def update_pa_task(uid: str, msg: str) -> dict | None:
    m = re.match(
        r"^(?:update|change|set|edit)\s+task\s+#?(\d+)\s+(title|description|due\s*date)\s+to\s+(.+)$",
        msg.strip(),
        flags=re.I,
    )
    if not m:
        return None

    tid = int(m.group(1))
    field = m.group(2).lower().replace(" ", "")
    value = m.group(3).strip()

    if field == "duedate":
        _, parsed_due = extract_due_date(value)
        if not parsed_due:
            return {
                "action": "update",
                "success": False,
                "message": "Please provide a due date as YYYY-MM-DD, today, or tomorrow.",
            }
        col, val = "due_date", parsed_due
    elif field == "title":
        col, val = "title", value[:200]
    else:
        col, val = "description", value[:1000]

    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                f"UPDATE tasks SET {col}=%s WHERE id=%s AND user_id=%s RETURNING id, title, due_date",
                (val, tid, uid),
            )
            row = q.fetchone()
        c.commit()

    if not row:
        return {"action": "update", "success": False, "message": f"Task #{tid} was not found."}
    return {"action": "update", "success": True, "task_id": row[0], "title": row[1], "field": col, "value": str(val)}


def delete_pa_task(uid: str, msg: str) -> dict | None:
    lower = msg.strip().lower()
    if not (lower.startswith("delete task") or lower.startswith("remove task") or lower.startswith("confirm delete task")):
        return None

    confirmed = lower.startswith("confirm delete task")
    m = re.search(r"#?(\d+)", lower)
    if not m:
        return {
            "action": "delete",
            "success": False,
            "message": "Please specify the task ID (for example: 'delete task 1').",
        }
    tid = int(m.group(1))

    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("SELECT id, title FROM tasks WHERE id=%s AND user_id=%s", (tid, uid))
            row = q.fetchone()
            if not row:
                return {"action": "delete", "success": False, "message": f"Task #{tid} was not found."}
            if not confirmed:
                return {
                    "action": "delete_confirm_required",
                    "task_id": row[0],
                    "title": row[1],
                    "message": (
                        f"Confirmation required before deleting task #{row[0]} ('{row[1]}'). "
                        f"Reply with: confirm delete task {row[0]}"
                    ),
                }
            q.execute("DELETE FROM tasks WHERE id=%s AND user_id=%s", (tid, uid))
        c.commit()

    return {"action": "delete", "success": True, "task_id": row[0], "title": row[1]}


def list_pa_tasks(uid: str, msg: str) -> dict | None:
    lower = msg.strip().lower()
    task_words = ("task", "tasks", "todo", "to-do", "to do")
    query_words = (
        "list", "show", "what", "view", "check", "get", "my ", "any ",
        "pending", "completed", "overdue", "remaining", "open",
    )

    if not (any(w in lower for w in task_words) and any(w in lower for w in query_words)):
        return None

    if "overdue" in lower:
        filter_name = "overdue"
        sql = (
            "SELECT id, title, due_date, status FROM tasks "
            "WHERE user_id=%s AND status='pending' AND due_date < CURRENT_DATE ORDER BY due_date ASC, id DESC"
        )
    elif any(w in lower for w in ("completed", "finished", "done")):
        filter_name = "completed"
        sql = "SELECT id, title, due_date, status FROM tasks WHERE user_id=%s AND status='completed' ORDER BY id DESC"
    elif any(w in lower for w in ("pending", "open", "remaining", "left", "upcoming")):
        filter_name = "pending"
        sql = (
            "SELECT id, title, due_date, status FROM tasks "
            "WHERE user_id=%s AND status='pending' ORDER BY due_date NULLS LAST, id DESC"
        )
    else:
        filter_name = "all"
        sql = "SELECT id, title, due_date, status FROM tasks WHERE user_id=%s ORDER BY status, due_date NULLS LAST, id DESC"

    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(sql, (uid,))
            rows = q.fetchall()

    items = [{"id": r[0], "title": r[1], "due_date": str(r[2]) if r[2] else None, "status": r[3]} for r in rows]
    return {"action": "list", "filter": filter_name, "count": len(items), "tasks": items}


def handle_pa_intent(uid: str, msg: str) -> dict | None:
    """Dispatch natural-language PA task commands against PostgreSQL."""
    for fn in (delete_pa_task, update_pa_task, complete_pa_task, create_pa_task, list_pa_tasks):
        result = fn(uid, msg)
        if result is not None:
            return result
    return None


def format_pa_task_note(task: dict) -> str:
    """Format a PA task execution result into a grounded system-prompt note."""
    act = task.get("action")
    if act == "list":
        if task["tasks"]:
            lines = [
                f"- #{t['id']}: {t['title']} (status: {t['status']}, due: {t['due_date'] or 'none'})"
                for t in task["tasks"]
            ]
            return (
                f"LIVE DATABASE TASKS ({task['filter']}, count={task['count']}):\n"
                + "\n".join(lines)
                + "\nReport ONLY these tasks accurately."
            )
        return f"LIVE DATABASE TASKS ({task['filter']}): None found. Tell the user there are no {task['filter']} tasks."
    if act == "create":
        return f"CONFIRMED: Created task #{task['id']} ('{task['title']}', due: {task.get('due_date') or 'none'}) in PostgreSQL. Confirm this."
    if act == "complete" and task.get("success"):
        return f"CONFIRMED: Marked task #{task['task_id']} ('{task['title']}') as completed in PostgreSQL. Confirm this."
    if act == "update" and task.get("success"):
        return f"CONFIRMED: Updated task #{task['task_id']} {task['field']} to '{task['value']}' in PostgreSQL. Confirm this."
    if act == "delete_confirm_required":
        return f"ACTION NOT EXECUTED: {task['message']} Ask the user to confirm."
    if act == "delete" and task.get("success"):
        return f"CONFIRMED: Permanently deleted task #{task['task_id']} ('{task['title']}') from PostgreSQL. Confirm this."
    return f"FAILED: {task.get('message', 'Task action failed.')} Do NOT claim success; explain the error."

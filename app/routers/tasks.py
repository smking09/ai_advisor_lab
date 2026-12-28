from fastapi import APIRouter, Depends, HTTPException

from app.db import log_audit, pool, user_id
from app.schemas import BulkTaskRequest, TaskExtractRequest, TaskRequest, TaskUpdateRequest
from app.services.task_alerts import enrich_tasks_with_alerts, summarize_task_alerts
from app.services.task_extractor import extract_suggested_tasks

router = APIRouter()


def _fetch_user_tasks(uid: str) -> list[dict]:
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "SELECT id,title,description,due_date,status,created_at FROM tasks "
                "WHERE user_id=%s ORDER BY status,due_date NULLS LAST,id DESC",
                (uid,),
            )
            rows = q.fetchall()
    return [
        {"id": r[0], "title": r[1], "description": r[2], "due_date": r[3], "status": r[4], "created_at": r[5]}
        for r in rows
    ]


@router.get("/api/tasks")
def list_tasks(uid: str = Depends(user_id)):
    return enrich_tasks_with_alerts(_fetch_user_tasks(uid))


@router.get("/api/tasks/alerts")
def get_task_alerts(uid: str = Depends(user_id)):
    """Return overdue, due-soon, upcoming tasks plus memory-driven compliance reminders."""
    tasks = _fetch_user_tasks(uid)
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("SELECT fact FROM memories WHERE user_id=%s ORDER BY id DESC LIMIT 30", (uid,))
            mem_facts = [r[0] for r in q.fetchall()]
    return summarize_task_alerts(tasks, memories=mem_facts)


@router.post("/api/tasks")
def add_task(body: TaskRequest, uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "INSERT INTO tasks(user_id,title,description,due_date) VALUES(%s,%s,%s,%s) RETURNING id",
                (uid, body.title, body.description, body.due_date or None),
            )
            tid = q.fetchone()[0]
        c.commit()
    return {"id": tid, "title": body.title, "due_date": body.due_date, "status": "pending"}


@router.post("/api/tasks/bulk")
def add_tasks_bulk(body: BulkTaskRequest, uid: str = Depends(user_id)):
    """Persist multiple compliance/advisory tasks handed off from Lawyer or Cofounder."""
    created = []
    with pool.connection() as c:
        with c.cursor() as q:
            for item in body.tasks:
                q.execute(
                    "INSERT INTO tasks(user_id,title,description,due_date) VALUES(%s,%s,%s,%s) RETURNING id",
                    (uid, item.title[:300], item.description, item.due_date or None),
                )
                tid = q.fetchone()[0]
                created.append({"id": tid, "title": item.title[:300], "due_date": item.due_date, "status": "pending"})
        c.commit()
    log_audit(uid, "cross_agent_task_handoff", {"count": len(created), "titles": [t["title"] for t in created]})
    return {"created": created, "count": len(created)}


@router.post("/api/tasks/extract")
def extract_tasks_endpoint(body: TaskExtractRequest, _uid: str = Depends(user_id)):
    """Preview actionable compliance tasks extracted from an advisory text."""
    return {"suggested_tasks": extract_suggested_tasks(body.text, source_note=body.source_note)}


@router.patch("/api/tasks/{tid}")
def update_task(tid: int, body: TaskUpdateRequest, uid: str = Depends(user_id)):
    fields = []
    vals = []
    if body.title is not None:
        fields.append("title=%s")
        vals.append(body.title)
    if body.description is not None:
        fields.append("description=%s")
        vals.append(body.description)
    if body.due_date is not None:
        fields.append("due_date=%s")
        vals.append(body.due_date or None)
    if body.status is not None:
        fields.append("status=%s")
        vals.append(body.status)
    if not fields:
        raise HTTPException(400, "No fields to update")

    vals.extend([tid, uid])
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id=%s AND user_id=%s RETURNING id", tuple(vals))
            row = q.fetchone()
        c.commit()
    if not row:
        raise HTTPException(404, "Task not found")
    return {"id": tid, "updated": True}


@router.patch("/api/tasks/{tid}/complete")
def finish_task(tid: int, uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("UPDATE tasks SET status='completed' WHERE id=%s AND user_id=%s RETURNING id", (tid, uid))
            row = q.fetchone()
        c.commit()
    if not row:
        raise HTTPException(404, "Task not found")
    return {"id": tid, "status": "completed"}


@router.delete("/api/tasks/{tid}")
def delete_task(tid: int, uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("DELETE FROM tasks WHERE id=%s AND user_id=%s RETURNING id", (tid, uid))
            row = q.fetchone()
        c.commit()
    if not row:
        raise HTTPException(404, "Task not found")
    return {"deleted": tid}

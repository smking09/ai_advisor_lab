from fastapi import APIRouter, Depends, HTTPException

from app.db import pool, user_id
from app.schemas import MemoryRequest

router = APIRouter()


@router.get("/api/memories")
def list_memories(uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("SELECT id,fact,category,created_at FROM memories WHERE user_id=%s ORDER BY id DESC", (uid,))
            rows = q.fetchall()
    return [{"id": r[0], "fact": r[1], "category": r[2], "created_at": r[3]} for r in rows]


@router.post("/api/memories")
def save_memory(body: MemoryRequest, uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "INSERT INTO memories(user_id,fact,category) VALUES(%s,%s,%s) RETURNING id",
                (uid, body.fact, body.category),
            )
            mid = q.fetchone()[0]
        c.commit()
    return {"id": mid}


@router.delete("/api/memories/{mid}")
def remove_memory(mid: int, uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("DELETE FROM memories WHERE id=%s AND user_id=%s RETURNING id", (mid, uid))
            row = q.fetchone()
        c.commit()
    if not row:
        raise HTTPException(404, "Memory not found")
    return {"deleted": mid}

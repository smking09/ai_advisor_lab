import json
import time
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from guardrails import validate_output
from app.db import log_audit, pool, user_id
from app.schemas import ChatRequest
from app.services.chat import prepare, prepare_steps, save_msg
from app.services.ollama import ollama_chat, ollama_chat_with_meta
from app.services.task_extractor import extract_suggested_tasks

router = APIRouter()


@router.post("/api/chat")
def chat_api(body: ChatRequest, uid: str = Depends(user_id)):
    started = time.perf_counter()
    cid, msgs, task, clean_msg, citations, suggested_memories, in_flags, telemetry = prepare(uid, body)
    raw_answer, chat_meta = ollama_chat_with_meta(msgs)
    out = validate_output(raw_answer, body.assistant, clean_msg, has_rag_evidence=bool(citations))
    if out.flags:
        log_audit(uid, "output_guardrail", {"assistant": body.assistant, "blocked": out.blocked, "flags": out.flags})
    suggested_tasks = (
        extract_suggested_tasks(out.text, citations=citations)
        if (body.assistant in ("lawyer", "cofounder") and not out.blocked)
        else []
    )
    telemetry.update(
        {
            "chat_model": chat_meta["model"],
            "prompt_tokens": chat_meta["prompt_tokens"],
            "completion_tokens": chat_meta["completion_tokens"],
            "total_tokens": chat_meta["total_tokens"] + int(telemetry.get("embed_tokens") or 0),
            "tokens_per_sec": chat_meta["tokens_per_sec"],
            "generation_ms": chat_meta["generation_ms"],
            "load_ms": chat_meta["load_ms"],
            "total_ms": int((time.perf_counter() - started) * 1000),
            "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
    )
    save_msg(
        cid,
        "assistant",
        out.text,
        metadata={
            "citations": citations,
            "suggested_tasks": suggested_tasks,
            "suggested_memories": suggested_memories,
            "telemetry": telemetry,
        },
    )
    return {
        "conversation_id": cid,
        "assistant": body.assistant,
        "answer": out.text,
        "citations": citations,
        "suggested_tasks": suggested_tasks,
        "suggested_memories": suggested_memories,
        "telemetry": telemetry,
        "task_created": task,
        "guardrail_flags": in_flags + out.flags,
        "duration_ms": telemetry["total_ms"],
    }


@router.post("/api/chat/stream")
def stream_api(body: ChatRequest, uid: str = Depends(user_id)):
    def events():
        req_start = time.perf_counter()
        prep = None
        response = None
        try:
            for evt in prepare_steps(uid, body):
                if evt.get("type") == "prepared":
                    prep = evt
                else:
                    yield "data: " + json.dumps(evt) + "\n\n"

            cid = prep["cid"]
            msgs = prep["msgs"]
            task = prep["task"]
            clean_msg = prep["clean_msg"]
            citations = prep["citations"]
            suggested_memories = prep.get("suggested_memories") or []
            in_flags = prep["in_flags"]
            telemetry = prep["telemetry"]

            yield "data: " + json.dumps(
                {
                    "type": "status",
                    "stage": "generating",
                    "label": (
                        f"Matched {telemetry['chunks_matched']}/{telemetry['chunks_scanned']} chunks "
                        f"({telemetry['search_ms']}ms) • Pulling {telemetry['chat_model']}..."
                    ),
                    "telemetry": telemetry,
                    "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                }
            ) + "\n\n"

            gen_start = time.perf_counter()
            ttft_ms = None
            response = ollama_chat(msgs, True)
            all_text = []
            last_item = {}

            for line in response.iter_lines():
                if not line:
                    continue
                item = json.loads(line.decode())
                last_item = item
                token = item.get("message", {}).get("content", "")
                if token:
                    if ttft_ms is None:
                        ttft_ms = int((time.perf_counter() - gen_start) * 1000)
                    all_text.append(token)
                    yield "data: " + json.dumps({"token": token}) + "\n\n"
                if item.get("done"):
                    break

            raw_answer = "".join(all_text)
            out = validate_output(raw_answer, body.assistant, clean_msg, has_rag_evidence=bool(citations))
            if out.flags:
                log_audit(
                    uid,
                    "output_guardrail",
                    {"assistant": body.assistant, "blocked": out.blocked, "flags": out.flags},
                )
            if out.text.startswith(raw_answer) and len(out.text) > len(raw_answer):
                yield "data: " + json.dumps({"token": out.text[len(raw_answer) :]}) + "\n\n"

            suggested_tasks = (
                extract_suggested_tasks(out.text, citations=citations)
                if (body.assistant in ("lawyer", "cofounder") and not out.blocked)
                else []
            )

            prompt_tokens = int(last_item.get("prompt_eval_count") or 0)
            completion_tokens = int(last_item.get("eval_count") or len(all_text))
            eval_ns = int(last_item.get("eval_duration") or 0)
            tok_per_sec = (
                round(completion_tokens / (eval_ns / 1e9), 1)
                if eval_ns > 0 and completion_tokens > 0
                else None
            )
            telemetry.update(
                {
                    "chat_model": last_item.get("model") or telemetry["chat_model"],
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens + int(telemetry.get("embed_tokens") or 0),
                    "tokens_per_sec": tok_per_sec,
                    "ttft_ms": ttft_ms,
                    "generation_ms": int((time.perf_counter() - gen_start) * 1000),
                    "load_ms": round(int(last_item.get("load_duration") or 0) / 1e6, 1),
                    "total_ms": int((time.perf_counter() - req_start) * 1000),
                    "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                }
            )

            save_msg(
                cid,
                "assistant",
                out.text,
                metadata={
                    "citations": citations,
                    "suggested_tasks": suggested_tasks,
                    "suggested_memories": suggested_memories,
                    "telemetry": telemetry,
                },
            )
            done_payload = {
                "done": True,
                "conversation_id": cid,
                "citations": citations,
                "suggested_tasks": suggested_tasks,
                "suggested_memories": suggested_memories,
                "telemetry": telemetry,
                "task_created": task,
                "guardrail_flags": in_flags + out.flags,
            }
            if out.blocked or (not out.text.startswith(raw_answer)):
                done_payload["replace_answer"] = out.text
            yield "data: " + json.dumps(done_payload) + "\n\n"
        except HTTPException as e:
            yield "data: " + json.dumps({"error": e.detail}) + "\n\n"
        finally:
            if response is not None:
                response.close()

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/api/conversations")
def list_conversations(uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "SELECT id,assistant,title,created_at,updated_at FROM conversations "
                "WHERE user_id=%s ORDER BY updated_at DESC LIMIT 100",
                (uid,),
            )
            rows = q.fetchall()
    return [
        {"id": r[0], "assistant": r[1], "title": r[2], "created_at": r[3], "updated_at": r[4]}
        for r in rows
    ]


@router.get("/api/conversations/{cid}")
def get_conversation(cid: int, uid: str = Depends(user_id)):
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("SELECT id,assistant,title FROM conversations WHERE id=%s AND user_id=%s", (cid, uid))
            convo = q.fetchone()
            if not convo:
                raise HTTPException(404, "Conversation not found")
            q.execute(
                "SELECT role,content,metadata,created_at FROM messages WHERE conversation_id=%s ORDER BY id",
                (cid,),
            )
            rows = q.fetchall()
    messages = []
    for role, content, meta, created_at in rows:
        meta = meta or {}
        messages.append(
            {
                "role": role,
                "content": content,
                "citations": meta.get("citations") or [],
                "suggested_tasks": meta.get("suggested_tasks") or [],
                "suggested_memories": meta.get("suggested_memories") or [],
                "telemetry": meta.get("telemetry"),
                "created_at": created_at,
            }
        )
    return {
        "id": convo[0],
        "assistant": convo[1],
        "title": convo[2],
        "messages": messages,
    }

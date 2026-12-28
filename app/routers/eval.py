from pathlib import Path
from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse

from app.db import user_id
from app.schemas import EvalRunRequest
from app.services.eval_service import get_eval_overview, load_eval_questions, run_eval_suite

router = APIRouter()
PROJECT_ROOT = Path(__file__).resolve().parents[2]


@router.get("/eval", response_class=HTMLResponse)
def eval_page():
    p = PROJECT_ROOT / "eval.html"
    if not p.exists():
        return HTMLResponse("<h1>eval.html not found</h1>", status_code=404)
    return HTMLResponse(p.read_text(encoding="utf-8"))


@router.get("/api/eval")
def eval_overview():
    """Return latest RAG eval scorecard, historical model comparison runs, and metadata."""
    return get_eval_overview()


@router.get("/api/eval/questions")
def eval_questions():
    """Return the active evaluation question suite."""
    qs = load_eval_questions()
    return {"count": len(qs), "questions": qs}


@router.post("/api/eval/run")
def eval_run(body: EvalRunRequest, uid: str = Depends(user_id)):
    """Execute the RAG eval suite against the selected Ollama chat model and record history."""
    return run_eval_suite(
        uid=uid,
        chat_model=body.chat_model,
        retrieve_only=body.retrieve_only,
        max_questions=body.max_questions,
    )

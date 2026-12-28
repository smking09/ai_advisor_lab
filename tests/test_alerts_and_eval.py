"""Regression tests for PA deadline alerts, eval scoring, and hybrid RAG boosting."""

from __future__ import annotations

from datetime import date

from app.services.eval_service import score_eval_item
from app.services.rag import _keyword_boost, cosine
from app.services.task_alerts import build_proactive_reminders, classify_task_alert, summarize_task_alerts


def test_classify_task_alerts():
    today = date(2026, 12, 28)
    assert classify_task_alert("pending", "2026-12-20", today=today) == ("overdue", -8)
    assert classify_task_alert("pending", "2026-12-31", today=today) == ("due_soon", 3)
    assert classify_task_alert("pending", "2027-01-15", today=today) == ("upcoming", 18)
    assert classify_task_alert("pending", "2027-06-01", today=today) == ("scheduled", 155)
    assert classify_task_alert("completed", "2026-12-20", today=today) == ("completed", None)
    assert classify_task_alert("pending", None, today=today) == ("none", None)


def test_proactive_wyoming_annual_report_and_form_5472_reminders():
    today = date(2026, 12, 28)
    memories = [
        "Entity type: Wyoming single-member LLC",
        "Formation date: December 2026",
        "Owner residency: Non-U.S. resident / foreign-owned",
    ]
    reminders = build_proactive_reminders(memories, existing_tasks=[], today=today)
    ids = {r["id"] for r in reminders}
    assert "wy-annual-report" in ids
    assert "irs-form-5472" in ids

    wy = next(r for r in reminders if r["id"] == "wy-annual-report")
    assert wy["due_date"] == "2027-12-01"

    summary = summarize_task_alerts(
        tasks=[
            {"id": 1, "title": "Old filing", "due_date": "2026-12-10", "status": "pending"},
            {"id": 2, "title": "File SS-4", "due_date": "2026-12-30", "status": "pending"},
        ],
        memories=memories,
        today=today,
    )
    assert summary["counts"]["overdue"] == 1
    assert summary["counts"]["due_soon"] == 1
    assert summary["counts"]["proactive"] >= 2


def test_eval_scoring():
    hit, kw = score_eval_item(
        expected_doc_ids=["wy-llc-formation-articles"],
        retrieved_ids=["wy-llc-formation-articles", "irs-ein-requirements-llc"],
        expected_keywords=["$100", "WyoBiz"],
        answer="The filing fee is $100 via WyoBiz.",
        generate_answers=True,
    )
    assert hit is True
    assert kw is True

    hit2, kw2 = score_eval_item(
        expected_doc_ids=["wy-llc-annual-report-tax"],
        retrieved_ids=["irs-ein-requirements-llc"],
        expected_keywords=["dissolution"],
        answer="An EIN is issued by the IRS.",
        generate_answers=True,
    )
    assert hit2 is False
    assert kw2 is False


def test_rag_cosine_and_legal_keyword_boost():
    assert abs(cosine([1.0, 0.0], [1.0, 0.0]) - 1.0) < 1e-6
    assert cosine([1.0, 0.0], [0.0, 1.0]) == 0.0

    b_match = _keyword_boost(
        "What does Notice 2026-72 say about § 274(o)?",
        "Under Notice 2026-72, § 274(o) disallows certain meal expenses.",
        "Notice 2026-72, PDF p. 25",
        "Notice 2026-72",
    )
    b_miss = _keyword_boost(
        "What does Notice 2026-72 say about § 274(o)?",
        "Wyoming LLC Articles of Organization filing instructions.",
        "wy-llc-formation-articles",
        "wy-llc-formation-articles",
    )
    assert b_match > b_miss
    assert b_match > 0.18

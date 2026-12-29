"""Regression tests for compliance task extraction, smart auto-memory, and prompt overrides."""

from __future__ import annotations

import pytest

from app.schemas import ChatRequest
from app.services.chat import build_prompt_messages
from app.services.memory_extractor import extract_suggested_memories
from app.services.task_extractor import extract_suggested_tasks


def test_task_extractor_parses_dates_citations_and_skips_negatives():
    answer = (
        "1. A Wyoming LLC must file Articles of Organization and appoint a registered agent [1].\n"
        "2. Submit written comments under Notice 2026-72 by February 12, 2027 [2].\n"
        "3. A single-member LLC without employees does not need an EIN for federal income tax [3].\n"
        "4. File Form 5472 before 2027-04-15 [3]."
    )
    citations = [
        {"index": 1, "citation": "Wyoming SOS, WyoBiz"},
        {"index": 2, "citation": "Notice 2026-72, PDF p. 31"},
        {"index": 3, "citation": "IRS SMLLC Guidance"},
    ]
    tasks = extract_suggested_tasks(answer, citations=citations)
    assert len(tasks) == 3
    assert all("does not need" not in t["title"].lower() for t in tasks)
    assert tasks[0]["source_citation"] == "Wyoming SOS, WyoBiz"
    assert tasks[1]["due_date"] == "2027-02-12"
    assert tasks[1]["source_citation"] == "Notice 2026-72, PDF p. 31"
    assert tasks[2]["due_date"] == "2027-04-15"


def test_memory_extractor_detects_founder_facts_and_deduplicates():
    msg = (
        "I formed a Wyoming single-member LLC in December 2026. "
        "We have 3 employees and I am a non-U.S. resident owner."
    )
    suggestions = extract_suggested_memories(msg, existing_memories=[])
    facts = [s["fact"] for s in suggestions]
    assert any("Wyoming" in f and "single-member LLC" in f for f in facts)
    assert any("December 2026" in f for f in facts)
    assert any("Employees: 3" in f for f in facts)
    assert any("Non-U.S. resident" in f for f in facts)

    # Deduplication: already-saved entity & employee count should not reappear.
    existing = ["Entity type: Wyoming single-member LLC", "Employees: 3"]
    filtered = extract_suggested_memories(msg, existing_memories=existing)
    filtered_facts = [s["fact"] for s in filtered]
    assert not any("Wyoming single-member LLC" in f for f in filtered_facts)
    assert not any("Employees: 3" in f for f in filtered_facts)
    assert any("December 2026" in f for f in filtered_facts)


def test_memory_extractor_ignores_generic_questions():
    q = "What is the filing fee for a Wyoming LLC?"
    assert extract_suggested_memories(q, existing_memories=[]) == []


def test_editable_system_prompt_override_and_empty_input_validation(monkeypatch):
    monkeypatch.setattr("app.services.chat.memories", lambda _uid: [])
    msgs, cites = build_prompt_messages(
        uid="demo-user",
        assistant="lawyer",
        message="What is a Wyoming LLC?",
        hist=[],
        docs=[],
        system_override="Answer in 2 bullet points only.",
    )
    assert msgs[0]["role"] == "system"
    assert msgs[0]["content"].startswith("Answer in 2 bullet points only.")
    assert cites == []

    with pytest.raises(Exception):
        ChatRequest(assistant="lawyer", message="")

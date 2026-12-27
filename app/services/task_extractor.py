"""Extract actionable compliance & founder tasks from Lawyer/Cofounder responses."""

from __future__ import annotations

import re
from datetime import datetime

MONTH_DATE_RE = re.compile(
    r"\b((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4})\b",
    re.I,
)
ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")

ACTION_PATTERNS = re.compile(
    r"\b(?:"
    r"must\s+(?:file|submit|obtain|apply|maintain|pay|elect|enroll|provide|furnish|keep|register|appoint)|"
    r"required\s+to\s+(?:file|submit|obtain|apply|maintain|pay|elect|enroll|provide|furnish|register)|"
    r"should\s+(?:file|submit|obtain|apply|maintain|pay|elect|register|consult|verify)|"
    r"need(?:s)?\s+to\s+(?:file|submit|obtain|apply|maintain|pay|elect|register)|"
    r"file\s+(?:Form\s+[A-Z0-9\-]+|Articles\s+of\s+Organization|an?\s+Annual\s+Report|a\s+Certificate)|"
    r"apply\s+for\s+(?:an?\s+)?EIN|"
    r"submit\s+(?:written\s+)?comments|"
    r"appoint\s+(?:a\s+)?registered\s+agent|"
    r"withdraw\s+default\s+contributions"
    r")\b",
    re.I,
)

DEADLINE_HINT_RE = re.compile(
    r"\b(?:by|before|within\s+\d+\s+days|after\s+\w+\s+\d{1,2},\s+\d{4}|due\s+every\s+year|anniversary\s+month|on\s+the\s+first\s+day)\b",
    re.I,
)

NEGATIVE_LINE_RE = re.compile(
    r"\b(?:do\s+not\s+need|not\s+required|no\s+requirement|does\s+not\s+apply|cannot\s+be\s+relied|not\s+disallowed)\b",
    re.I,
)


def _parse_explicit_date(text: str) -> str | None:
    """Parse an explicit YYYY-MM-DD or 'Month DD, YYYY' date into ISO YYYY-MM-DD."""
    m_iso = ISO_DATE_RE.search(text)
    if m_iso:
        return m_iso.group(1)
    m_mon = MONTH_DATE_RE.search(text)
    if m_mon:
        try:
            dt = datetime.strptime(m_mon.group(1).title(), "%B %d, %Y")
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            return None
    return None


def _clean_task_title(sentence: str) -> str:
    """Condense a legal/advisory sentence into a concise imperative task title."""
    s = re.sub(r"\[[^\]]+\]", "", sentence)  # strip inline [1] or [Citation]
    s = re.sub(r"^[\s\-\*\d\.\)]+", "", s)
    s = re.sub(r"\*\*|\*", "", s)
    s = " ".join(s.split()).strip(" .:-")
    # Trim leading subject boilerplate like "Under § X, an LLC must " -> "File / ..."
    s = re.sub(
        r"^(?:under\s+[^,]+,\s*)?(?:a|an|the)?\s*(?:wyoming\s+llc|single-member\s+llc|multi-member\s+llc|llc|employer|plan|taxpayer|you)\s+"
        r"(?:must|should|is\s+required\s+to|are\s+required\s+to|needs?\s+to)\s+",
        "",
        s,
        flags=re.I,
    )
    if s:
        s = s[0].upper() + s[1:]
    return s[:160].rstrip(" ,;:-")


def extract_suggested_tasks(
    answer: str,
    citations: list[dict] | None = None,
    source_note: str | None = None,
    max_tasks: int = 5,
) -> list[dict]:
    """Extract actionable compliance/founder tasks from an advisor answer."""
    if not answer or not answer.strip():
        return []

    cite_map = {str(c.get("index")): c.get("citation") for c in (citations or []) if c.get("index")}
    # Split into bullet lines and sentences cleanly.
    raw_units: list[str] = []
    for line in answer.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\[(])", line):
            sent = sent.strip()
            if len(sent) >= 20:
                raw_units.append(sent)

    tasks: list[dict] = []
    seen_titles: set[str] = set()

    for unit in raw_units:
        if NEGATIVE_LINE_RE.search(unit):
            continue
        has_action = bool(ACTION_PATTERNS.search(unit))
        has_deadline = bool(DEADLINE_HINT_RE.search(unit))
        if not (has_action or has_deadline):
            continue

        title = _clean_task_title(unit)
        if len(title) < 12:
            continue
        norm_key = re.sub(r"[^a-z0-9]+", "", title.lower())[:50]
        if norm_key in seen_titles:
            continue
        seen_titles.add(norm_key)

        due_date = _parse_explicit_date(unit)
        # Match inline [1] references to exact citation strings.
        refs = [cite_map[m] for m in re.findall(r"\[(\d+)\]", unit) if m in cite_map]
        if not refs and source_note:
            refs = [source_note]
        elif not refs and citations:
            refs = [citations[0].get("citation")]

        desc_parts = [re.sub(r"\s+", " ", unit).strip()]
        if refs and refs[0]:
            desc_parts.append(f"Source: {'; '.join(dict.fromkeys(r for r in refs if r))}")

        tasks.append(
            {
                "title": title,
                "description": "\n".join(desc_parts)[:900],
                "due_date": due_date,
                "source_citation": refs[0] if refs else None,
            }
        )
        if len(tasks) >= max_tasks:
            break

    return tasks

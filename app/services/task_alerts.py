"""Proactive PA deadline alert calculations and memory-driven compliance reminders."""

from __future__ import annotations

import re
from datetime import date, datetime

MONTH_MAP = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

FORMATION_MONTH_RE = re.compile(
    r"\b(?:formed|formation\s+date|incorporated|registered|founded|started)\b[^.\n]{0,30}?\b("
    + "|".join(MONTH_MAP.keys())
    + r")\.?\s*(?:(\d{1,2}),?\s*)?(\d{4})\b",
    re.I,
)
FORMATION_ISO_RE = re.compile(
    r"\b(?:formed|formation\s+date|incorporated|registered|founded|started)\b[^.\n]{0,30}?\b(\d{4})-(\d{2})-(\d{2})\b",
    re.I,
)


def parse_task_date(val) -> date | None:
    """Convert a DB date object or ISO string into a datetime.date."""
    if val is None:
        return None
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    try:
        return date.fromisoformat(str(val)[:10])
    except ValueError:
        return None


def classify_task_alert(status: str, due_date_val, today: date | None = None, soon_days: int = 7) -> tuple[str, int | None]:
    """Return (alert_level, days_until_due) for a task."""
    today = today or date.today()
    if status == "completed":
        return "completed", None
    due = parse_task_date(due_date_val)
    if due is None:
        return "none", None
    delta = (due - today).days
    if delta < 0:
        return "overdue", delta
    if delta <= soon_days:
        return "due_soon", delta
    if delta <= 30:
        return "upcoming", delta
    return "scheduled", delta


def enrich_tasks_with_alerts(tasks: list[dict], today: date | None = None) -> list[dict]:
    """Attach alert_level and days_until_due to each task dict."""
    today = today or date.today()
    enriched = []
    for t in tasks:
        level, days = classify_task_alert(t.get("status", "pending"), t.get("due_date"), today=today)
        enriched.append(
            {
                **t,
                "due_date": str(t["due_date"])[:10] if t.get("due_date") else None,
                "alert_level": level,
                "days_until_due": days,
            }
        )
    return enriched


def _next_anniversary_first_of_month(month: int, formed_year: int, today: date) -> date:
    """Compute the next Wyoming Annual Report due date (1st day of anniversary month)."""
    candidate = date(max(today.year, formed_year + 1), month, 1)
    if candidate < today:
        candidate = date(candidate.year + 1, month, 1)
    return candidate


def build_proactive_reminders(
    memories: list[str],
    existing_tasks: list[dict] | None = None,
    today: date | None = None,
) -> list[dict]:
    """Generate proactive compliance reminders from saved user memories."""
    today = today or date.today()
    reminders: list[dict] = []
    existing_titles = " ".join((t.get("title") or "").lower() for t in (existing_tasks or []) if t.get("status") != "completed")
    joined = "\n".join(memories or [])
    lower_mem = joined.lower()

    has_wyoming = "wyoming" in lower_mem
    has_llc = "llc" in lower_mem or "limited liability" in lower_mem
    is_foreign_owned = any(k in lower_mem for k in ("foreign-owned", "non-u.s.", "non-us resident", "foreign owner"))

    # 1. Wyoming LLC Annual Report reminder (1st day of anniversary month, W.S. 17-29-209)
    if has_wyoming and has_llc and "annual report" not in existing_titles:
        formed_month: int | None = None
        formed_year: int | None = None
        m_iso = FORMATION_ISO_RE.search(joined)
        if m_iso:
            formed_year = int(m_iso.group(1))
            formed_month = int(m_iso.group(2))
        else:
            m_txt = FORMATION_MONTH_RE.search(joined)
            if m_txt:
                formed_month = MONTH_MAP.get(m_txt.group(1).lower())
                formed_year = int(m_txt.group(3))

        if formed_month and formed_year:
            due = _next_anniversary_first_of_month(formed_month, formed_year, today)
            days_left = (due - today).days
            reminders.append(
                {
                    "id": "wy-annual-report",
                    "title": f"File Wyoming LLC Annual Report ($60 min license tax)",
                    "description": (
                        "Under W.S. 17-29-209, Wyoming LLC Annual Reports are due on the 1st day of the anniversary month "
                        "of formation (60 days late triggers administrative dissolution). Source: sos.wyo.gov"
                    ),
                    "due_date": due.isoformat(),
                    "days_until_due": days_left,
                    "alert_level": "due_soon" if days_left <= 60 else "upcoming",
                    "source": "Wyoming SOS (W.S. 17-29-209)",
                }
            )

    # 2. Foreign-owned SMLLC Form 5472 + EIN check
    if is_foreign_owned and has_llc and "5472" not in existing_titles:
        reminders.append(
            {
                "id": "irs-form-5472",
                "title": "Verify EIN & annual Form 5472 filing for foreign-owned SMLLC",
                "description": (
                    "Foreign-owned U.S. disregarded single-member LLCs must obtain an EIN and file Form 5472 "
                    "with a pro forma Form 1120. Source: irs.gov (Form SS-4 & SMLLC guidance)"
                ),
                "due_date": None,
                "days_until_due": None,
                "alert_level": "due_soon",
                "source": "IRS Form SS-4 / SMLLC Guidance",
            }
        )

    # 3. Missing EIN reminder if user explicitly mentioned LLC without having an EIN
    if has_llc and "ein status: already obtained" not in lower_mem and "ein" not in existing_titles:
        if "no employees" not in lower_mem or is_foreign_owned:
            reminders.append(
                {
                    "id": "irs-ein-check",
                    "title": "Confirm whether your LLC needs an IRS EIN (Form SS-4)",
                    "description": (
                        "An EIN is required if your LLC has employees, excise taxes, multiple members, corporate election, "
                        "or is foreign-owned (Form 5472). Banks also commonly require one. Source: irs.gov"
                    ),
                    "due_date": None,
                    "days_until_due": None,
                    "alert_level": "upcoming",
                    "source": "IRS Publication 3402 / Form SS-4",
                }
            )

    return reminders


def summarize_task_alerts(
    tasks: list[dict],
    memories: list[str] | None = None,
    today: date | None = None,
) -> dict:
    """Build the full alert payload returned by GET /api/tasks/alerts."""
    today = today or date.today()
    enriched = enrich_tasks_with_alerts(tasks, today=today)
    overdue = [t for t in enriched if t["alert_level"] == "overdue"]
    due_soon = [t for t in enriched if t["alert_level"] == "due_soon"]
    upcoming = [t for t in enriched if t["alert_level"] == "upcoming"]
    proactive = build_proactive_reminders(memories or [], existing_tasks=enriched, today=today)
    return {
        "as_of_date": today.isoformat(),
        "counts": {
            "overdue": len(overdue),
            "due_soon": len(due_soon),
            "upcoming": len(upcoming),
            "proactive": len(proactive),
        },
        "overdue": overdue,
        "due_soon": due_soon,
        "upcoming": upcoming,
        "proactive_reminders": proactive,
    }

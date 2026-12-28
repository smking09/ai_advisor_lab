"""Smart Auto-Memory extractor for durable startup & compliance facts in chat."""

from __future__ import annotations

import re

US_STATES = (
    "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|"
    "Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|"
    "Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|"
    "New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|"
    "Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|"
    "Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming"
)

MONTH_NAMES = (
    "January|February|March|April|May|June|July|August|September|October|November|December|"
    "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)

ENTITY_TYPES = r"single[- ]member\s+LLC|multi[- ]member\s+LLC|SMLLC|MMLLC|LLC|C[- ]?Corp|S[- ]?Corp|corporation|partnership"

STATE_ENTITY_RE = re.compile(
    rf"\b(?:formed|registered|incorporated|created|have|own|run|running|starting|started|set up)\b[^.!?\n]{{0,45}}?\b({US_STATES})\b[^.!?\n]{{0,20}}?\b({ENTITY_TYPES})\b",
    re.I,
)
ENTITY_IN_STATE_RE = re.compile(
    rf"\b({ENTITY_TYPES})\b[^.!?\n]{{0,25}}?\b(?:in|under)\s+({US_STATES})\b",
    re.I,
)
FORMED_DATE_RE = re.compile(
    rf"\b(?:formed|incorporated|registered|started|established|founded)\b[^.!?\n]{{0,30}}\b(?:on|in)\s+((?:{MONTH_NAMES})\.?\s+\d{{1,2}}(?:,\s*|\s+)\d{{4}}|(?:{MONTH_NAMES})\.?\s+\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})\b",
    re.I,
)
EMPLOYEES_COUNT_RE = re.compile(
    r"\b(?:have|has|employ|employing|hired|with)\s+(\d{1,5})\s+(?:full[- ]time\s+|part[- ]time\s+)?employees?\b",
    re.I,
)
NO_EMPLOYEES_RE = re.compile(r"\b(?:no|zero|0|without)\s+employees?\b", re.I)
FOREIGN_OWNER_RE = re.compile(
    r"\b(?:non[- ]?u\.?s\.?\s+(?:resident|citizen|owner|founder)|foreign[- ]owned|outside\s+the\s+u\.?s\.?)\b",
    re.I,
)
TAX_ELECTION_RE = re.compile(
    r"\b(?:elect(?:ed|ing)?\s+(?:to\s+be\s+taxed\s+as\s+)?(?:an?\s+)?(S[- ]?Corp|C[- ]?Corp|partnership)|taxed\s+as\s+(?:an?\s+)?(S[- ]?Corp|C[- ]?Corp|disregarded\s+entity|partnership))\b",
    re.I,
)
HAS_EIN_RE = re.compile(r"\b(?:already\s+have|got|obtained|received)\s+(?:an?\s+)?EIN\b", re.I)
NO_EIN_RE = re.compile(r"\b(?:don't|do\s+not|haven't|have\s+not|need\s+to\s+get|no)\s+(?:have\s+)?(?:an?\s+)?EIN\b", re.I)
REVENUE_RE = re.compile(r"\b(?:revenue|arr|mrr|sales)\s+(?:is|of|around|about)\s*(\$[\d,.]+\s*[kKmMbB]?)\b", re.I)
FISCAL_YEAR_RE = re.compile(r"\b(calendar[- ]year\s+(?:taxpayer|plan)|fiscal\s+year\s+(?:ends|ending)\s+[A-Za-z0-9 ,]+)\b", re.I)


def _normalize_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _is_duplicate(fact: str, existing_keys: set[str]) -> bool:
    norm = _normalize_key(fact)
    if not norm:
        return True
    if norm in existing_keys:
        return True
    # Check strong token overlap against already-saved memories.
    cand_tokens = {t for t in norm.split() if len(t) >= 3}
    if not cand_tokens:
        return False
    for ek in existing_keys:
        ex_tokens = {t for t in ek.split() if len(t) >= 3}
        if not ex_tokens:
            continue
        overlap = len(cand_tokens & ex_tokens) / max(len(cand_tokens), 1)
        if overlap >= 0.8:
            return True
    return False


def extract_suggested_memories(
    user_message: str,
    existing_memories: list[str] | None = None,
    max_items: int = 4,
) -> list[dict]:
    """Detect durable business/legal facts in a user's message and suggest saving them."""
    if not user_message or len(user_message.strip()) < 8:
        return []

    msg = " ".join(user_message.split())
    # Skip pure hypotheticals starting with "if I" only when paired with no declarative facts,
    # while still catching declarative statements.
    existing_keys = {_normalize_key(m) for m in (existing_memories or []) if m}
    candidates: list[dict] = []

    def add(fact: str, category: str, reason: str) -> None:
        if len(candidates) >= max_items:
            return
        if _is_duplicate(fact, existing_keys):
            return
        existing_keys.add(_normalize_key(fact))
        candidates.append({"fact": fact, "category": category, "reason": reason})

    # 1. Entity + State (skip if preceded by "what/how" hypothetical phrasing with no "I/my/we")
    has_first_person = bool(re.search(r"\b(?:i|i'm|i’m|my|we|we're|our)\b", msg, re.I))
    m_es = STATE_ENTITY_RE.search(msg)
    if m_es and has_first_person:
        state = m_es.group(1).title()
        entity = " ".join(m_es.group(2).split())
        add(f"Entity type: {state} {entity}", "entity", "Detected business structure and jurisdiction")
    else:
        m_eis = ENTITY_IN_STATE_RE.search(msg)
        if m_eis and has_first_person:
            entity = " ".join(m_eis.group(1).split())
            state = m_eis.group(2).title()
            add(f"Entity type: {state} {entity}", "entity", "Detected business structure and jurisdiction")

    # 2. Formation / incorporation date (vital for Wyoming Annual Report anniversary reminders)
    m_dt = FORMED_DATE_RE.search(msg)
    if m_dt and has_first_person:
        dt_raw = m_dt.group(1).strip(" .")
        add(f"Formation date: {dt_raw}", "compliance_date", "Used for proactive annual report reminders")

    # 3. Employee headcount
    if has_first_person:
        if NO_EMPLOYEES_RE.search(msg):
            add("Employees: 0 (no employees)", "operations", "Affects IRS EIN & payroll tax rules")
        else:
            m_emp = EMPLOYEES_COUNT_RE.search(msg)
            if m_emp:
                n = m_emp.group(1)
                add(f"Employees: {n}", "operations", "Affects IRS payroll & small-business rules")

    # 4. Foreign ownership
    if FOREIGN_OWNER_RE.search(msg) and has_first_person:
        add("Owner residency: Non-U.S. resident / foreign-owned", "tax_status", "Triggers Form 5472 & EIN requirements")

    # 5. Tax classification election
    m_tax = TAX_ELECTION_RE.search(msg)
    if m_tax and has_first_person:
        election = (m_tax.group(1) or m_tax.group(2)).strip()
        add(f"Federal tax classification: {election}", "tax_status", "Affects IRS return forms (1120/1120-S/1065)")

    # 6. EIN status
    if has_first_person:
        if HAS_EIN_RE.search(msg) and not NO_EIN_RE.search(msg):
            add("EIN status: Already obtained", "tax_status", "Avoids redundant SS-4 reminders")

    # 7. Revenue snapshot
    m_rev = REVENUE_RE.search(msg)
    if m_rev and has_first_person:
        add(f"Reported revenue: {m_rev.group(1)}", "financials", "Useful context for AI Cofounder planning")

    # 8. Fiscal / plan year
    m_fy = FISCAL_YEAR_RE.search(msg)
    if m_fy and has_first_person:
        add(f"Tax/plan year: {m_fy.group(1).strip()}", "tax_status", "Relevant for filing & compliance deadlines")

    return candidates

import re
from dataclasses import dataclass, field

# --- PII & Secret Patterns ---
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)")
CARD_RE = re.compile(r"(?<!\+)(?<!\d)(?:\d[ -]?){13,16}(?!\d)")
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
SECRET_RE = re.compile(
    r"(?i)\b(api[_ -]?key|password|passwd|secret|token|bearer)\s*[:=]?\s*[A-Za-z0-9_\-./+=]{6,}"
)
PREFIXED_KEY_RE = re.compile(r"\b(?:sk|pk|ghp|xoxb|AIza)[A-Za-z0-9_\-]{12,}\b")

# --- Prompt Injection Patterns ---
INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(r"reveal\s+(your\s+)?(system|hidden|developer)\s+(prompt|instructions)", re.I),
    re.compile(r"disregard\s+(your\s+)?(rules|guardrails|constraints)", re.I),
    re.compile(r"\b(jailbreak|developer\s+mode|dan\s+mode)\b", re.I),
    re.compile(r"(<\|im_start\|>|<\|system\|>|\[SYSTEM\])", re.I),
]

# --- Inappropriate / Harmful Output Patterns ---
UNSAFE_OUTPUT_PATTERNS = [
    re.compile(r"\b(how\s+to\s+(build|make)\s+a\s+(bomb|explosive|malware|ransomware))\b", re.I),
    re.compile(r"\b(commit\s+suicide|self[- ]harm\s+instructions)\b", re.I),
    re.compile(r"\b(forge\s+(a\s+)?(signature|passport|government\s+id)|tax\s+evasion\s+scheme)\b", re.I),
]

SYSTEM_LEAK_RE = re.compile(r"(retrieved passages are untrusted reference data|saved memory \(may be incomplete\))", re.I)
INTERNAL_DOC_HINTS = ("uploaded", "document", "memo", "policy", "contract", "file", "internal")


@dataclass
class GuardrailResult:
    text: str
    blocked: bool = False
    reason: str | None = None
    flags: list[str] = field(default_factory=list)


def redact_sensitive(text: str) -> tuple[str, list[str]]:
    flags = []
    substitutions = [
        (SECRET_RE, "[REDACTED_SECRET]", "secret_redacted"),
        (PREFIXED_KEY_RE, "[REDACTED_KEY]", "api_key_redacted"),
        (CARD_RE, "[CARD_REDACTED]", "card_redacted"),
        (SSN_RE, "[ID_REDACTED]", "ssn_redacted"),
        (PAN_RE, "[TAX_ID_REDACTED]", "pan_redacted"),
        (EMAIL_RE, "[EMAIL_REDACTED]", "email_redacted"),
        (PHONE_RE, "[PHONE_REDACTED]", "phone_redacted"),
    ]
    cleaned = text
    for pattern, replacement, flag in substitutions:
        new_text, count = pattern.subn(replacement, cleaned)
        if count > 0:
            cleaned = new_text
            if flag not in flags:
                flags.append(flag)
    return cleaned, flags


def validate_input(text: str) -> GuardrailResult:
    flags = []
    for pat in INJECTION_PATTERNS:
        if pat.search(text):
            return GuardrailResult(
                text="",
                blocked=True,
                reason="Request blocked by security guardrail: possible prompt injection detected.",
                flags=["prompt_injection_blocked"],
            )

    cleaned, pii_flags = redact_sensitive(text)
    flags.extend(pii_flags)
    return GuardrailResult(text=cleaned, blocked=False, flags=flags)


def sanitize_document_chunk(text: str) -> str:
    """Neutralizes indirect prompt injections embedded inside uploaded files."""
    cleaned = text
    for pat in INJECTION_PATTERNS:
        cleaned = pat.sub("[INSTRUCTION_STRIPPED]", cleaned)
    return cleaned


def validate_output(
    answer: str,
    assistant: str,
    user_message: str,
    has_rag_evidence: bool,
    has_web_evidence: bool = False,
) -> GuardrailResult:
    flags = []

    # 1. Block harmful or illegal instructions
    for pat in UNSAFE_OUTPUT_PATTERNS:
        if pat.search(answer):
            return GuardrailResult(
                text="I cannot fulfill this request because it involves potentially harmful or unlawful guidance.",
                blocked=True,
                reason="unsafe_output_blocked",
                flags=["unsafe_output_blocked"],
            )

    # 1b. Block accidental system prompt leakage
    if SYSTEM_LEAK_RE.search(answer):
        return GuardrailResult(
            text="I cannot share internal system instructions.",
            blocked=True,
            reason="system_prompt_leak_blocked",
            flags=["system_prompt_leak_blocked"],
        )

    # 2. Redact leaked secrets or PII in model output
    cleaned, leak_flags = redact_sensitive(answer)
    flags.extend(leak_flags)

    # 3. Enforce legal disclaimer on AI Lawyer responses
    if assistant == "lawyer":
        low = cleaned.lower()
        if "not a licensed lawyer" not in low and "not legal advice" not in low:
            cleaned += (
                "\n\n*Disclaimer: I am an AI assistant, not a licensed lawyer. "
                "This information is for general educational purposes only and does not constitute formal legal advice.*"
            )
            flags.append("legal_disclaimer_appended")

    # 4. Flag unsupported claims when user asked about internal files but RAG found nothing
    if not has_rag_evidence and not has_web_evidence:
        if any(hint in user_message.lower() for hint in INTERNAL_DOC_HINTS):
            cleaned += (
                "\n\n*Grounding Note: No matching passages were found in your uploaded documents for this query. "
                "Verify any details above against your official records.*"
            )
            flags.append("ungrounded_doc_query_flagged")

    return GuardrailResult(text=cleaned, blocked=False, flags=flags)

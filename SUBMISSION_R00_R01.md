# First Assignment Submission — AI-R00 & AI-R01 (PoC V0.1)

**Repository:** `https://github.com/smking09/ai_advisor_lab.git`
**Commit Hash:** `<RUN git rev-parse --short HEAD AFTER PUSH>`
**Model Used:** `qwen2.5:3b` (chat) & `nomic-embed-text` (embeddings) via local Ollama (`http://localhost:11434`)
**UI Stack:** Streamlit (`streamlit_app.py`) + FastAPI (`main.py`)
**Research Notes (Page 02):** See [RESEARCH_NOTES_02.md](RESEARCH_NOTES_02.md) for the 8 fundamentals, pricing estimate, hallucination check, and lightweight product observations.

> **Scope Note for Reviewer:** Core AI-R00 and AI-R01 requirements (reusable model client module, editable system instructions, latency/token/status display, safe error handling, mocked tests, `.env.example`, cross-platform `README.md`) are implemented cleanly. Additional features in the repository (PostgreSQL, RAG, layout-aware PDF parser, OCR fallback, PA task handoff, Smart Auto-Memory, and `/eval`) were explored locally as R&D prototypes on public IRS/Wyoming data and are not deployed publicly.

---

## Part 1 — AI-R00: Core Concepts (In My Own Words)

1. **Model:** A trained neural network that predicts the next token given input text. In this project we use `qwen2.5:3b` locally via Ollama for reasoning/answering and `nomic-embed-text` for dense vector representations.
2. **API (Application Programming Interface):** The structured HTTP contract used to talk to the model server without loading weights directly in the UI. Our app sends JSON `POST /api/chat` and `POST /api/embed` requests through `app/services/ollama.py`.
3. **System Instructions:** The developer-controlled steering prompt placed in the `role: "system"` message before the user's question (e.g., instructing *AI Startup Lawyer* to give general formation info only, avoid inventing citations, and ask for jurisdiction). Users can also override these in the Streamlit UI under **Optional editable system instructions**.
4. **Tokens:** Sub-word pieces that models read and generate, which determine context limits and API billing. For example, a 38-page IRS Bulletin chunk (~900–1,200 chars) measured `~268–276` tokens in Ollama logs (`truncated = 0`).
5. **Conversation Context:** The ordered list of `system`, `user`, and `assistant` messages sent in each API call so the model understands follow-up questions. Because models are stateless between HTTP calls, the caller must pass recent context (`hist[-10:]`) on each turn.

### Sanitized Direct API Call & Response

```json
// Request: POST http://localhost:11434/api/chat
{
  "model": "qwen2.5:3b",
  "messages": [
    {"role": "system", "content": "Give general business formation info only; not legal advice."},
    {"role": "user", "content": "What is the filing fee for Wyoming LLC Articles of Organization?"}
  ],
  "stream": false
}

// Sanitized Response (no credentials/secrets)
{
  "model": "qwen2.5:3b",
  "message": {
    "role": "assistant",
    "content": "The Wyoming Secretary of State filing fee for domestic LLC Articles of Organization is $100.00 (plus a small processing fee if filed online via WyoBiz)."
  },
  "prompt_eval_count": 42,
  "eval_count": 34,
  "eval_duration": 810000000
}
```

---

## Part 2 — AI-R01: Graceful Error Handling Verification

- **Empty Input:** `ChatRequest` (`min_length=1`) rejects empty questions with HTTP `422`; Streamlit `st.chat_input` prevents empty submission.
- **Invalid Configuration / Missing `DATABASE_URL`:** `pydantic-settings` fails fast at startup with a clear validation message (never leaks passwords).
- **Provider / Timeout Error:** `app/services/ollama.py` catches `requests.RequestException` (timeout `(10, 600)` or stopped Ollama server) and raises HTTP `503` with a safe error message displayed cleanly in Streamlit (`st.error` / chat error).
- **Authentication / Guardrail Block:** `guardrails.py` blocks prompt-injection attempts with HTTP `400` and logs an audit entry without exposing `.env` secrets.

---

## Part 3 — Page 05 Experiment Log (12 Synthetic & Edge-Case Runs)

**Test Environment:** `qwen2.5:3b` + `nomic-embed-text` (local Ollama; API cost: `$0.00 / N/A (local model)`).
**Observed Aggregate Metrics (from `data/eval_results.json`):** `91.7%` Retrieval Hit Rate, `83.3%` Keyword Pass Rate.

| # | ID | Prompt (Synthetic / Edge Case) | Model | Result & Key Metrics | Observations |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | `q-wy-fee-01` | How much does it cost to file Wyoming LLC Articles of Organization, and what must the LLC name include? | `qwen2.5:3b` | Retrieved `wy-llc-formation-articles`; keyword check flagged `CHECK` before fee-PDF patch | Initial HTML menu page lacked `$100`; fixed by adding `LLC-ArticlesOrganization.pdf` & `BusinessFees.pdf` |
| 2 | `q-wy-annual-02` | *(Edge)* When is a Wyoming LLC Annual Report due, how is license tax calculated on $500k WY assets, and what if 70 days late? | `qwen2.5:3b` | Retrieved `wy-llc-annual-report-tax`; keyword check flagged `CHECK` before fee-PDF patch | Required combining W.S. 17-29-209 `$60` vs `$0.0002/dollar` rule + 60-day dissolution rule |
| 3 | `q-irs-ein-03` | Single-member Wyoming LLC with no employees/excise taxes — is an EIN required, and why get one? | `qwen2.5:3b` | **PASS** — hit `irs-ein-requirements-llc` | Correctly distinguished IRS income-tax rule (SSN allowed) vs. bank/state EIN requirements |
| 4 | `q-irs-ss4-04` | *(Edge)* On IRS Form SS-4, what should a single-member disregarded LLC enter on Lines 8a, 8b, and 9a? | `qwen2.5:3b` | **PASS** — hit `irs-form-ss4-llc-guide` | Accurate line-by-line Form SS-4 instructions (`Yes`, `1`, `Other: Disregarded entity`) |
| 5 | `q-irs-emp-05` | *(Edge)* Can a disregarded SMLLC report payroll taxes under personal SSN instead of an LLC EIN? | `qwen2.5:3b` | **PASS** — hit `irs-ein-requirements-llc` + `irs-llc-employment-excise-tax` | Correctly applied IRS separate-entity rule for employment taxes |
| 6 | `q-irs-foreign-06` | *(Edge)* Non-U.S. resident SMLLC with no U.S. employees — do I need an EIN and what form applies? | `qwen2.5:3b` | **PASS** — hit `irs-foreign-owned-smllc-5472` | Correctly identified mandatory EIN + Form 5472 + pro forma Form 1120 |
| 7 | `q-irs-elect-07` | What IRS forms does an LLC file for C-Corp vs S-Corp, and default multi-member LLC tax? | `qwen2.5:3b` | **PASS** — hit `irs-llc-corporate-elections` + `irs-multi-member-partnership` | Correctly cited Form 8832, Form 2553, and Form 1065 |
| 8 | `q-syn-01` | Synthetic: Wyoming LLC naming designators & restricted words | `qwen2.5:3b` | **PASS** — hit `wy-llc-naming-rules` | Cleanly retrieved naming rules |
| 9 | `q-syn-02` | Synthetic: When an LLC is required to obtain an EIN | `qwen2.5:3b` | **PASS** — hit `irs-ein-requirements-llc` | Consistent grounded answer |
| 10 | `q-syn-03` | Synthetic: Administrative dissolution & reinstatement | `qwen2.5:3b` | Hit `wy-llc-dissolution-reinstatement`; keyword `CHECK` | Retrieved exact doc; wording varied from synthetic keyword |
| 11 | `q-syn-04` | Synthetic: Disregarded entity Schedule C reporting | `qwen2.5:3b` | **PASS** — hit `irs-single-member-disregarded-entity` | Accurately cited Form 1040 Schedule C |
| 12 | `q-syn-05` | Synthetic: Combined EIN + Wyoming annual compliance | `qwen2.5:3b` | **PASS** — hit `irs-ein-requirements-llc` + `wy-llc-annual-report-tax` | Multi-doc retrieval succeeded |

---

## Known Limitations
1. A demo is **not** proof of production legal accuracy; small local models (`qwen2.5:3b`) can still miss edge-case nuances without strict grounding checks.
2. Local PostgreSQL 14 currently uses the `JSONB` vector fallback (`pgvector=False`) until the `pgvector` binary is installed.
3. Real scanned PDF OCR requires the native Windows Tesseract binary on `PATH`.

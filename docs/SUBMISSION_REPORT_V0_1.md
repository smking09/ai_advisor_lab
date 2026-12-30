# First Assignment Submission & Review Report (Page 06)

**Assignment:** AI-R00 / AI-R01 — PoC V0.1
**Team / reviewer:** Smarak / `<ASSIGNED_REVIEWER_NAME>`
**Date / commit:** `2026-12-30` / `4d0404b` (`https://github.com/smking09/ai_advisor_lab.git`, branch `main`)
**Status:** ready for review

---

### Objective

Demonstrate a reproducible, standalone local PoC V0.1 (`lab.py` + `app/llm.py`) that accepts a synthetic business question and optional editable system instructions, calls a real model API through a UI-independent module, displays text + status + token usage + latency, handles failures safely without leaking secrets, and passes mocked automated tests.

---

### Research findings

- **Stateless APIs & context:** Each `generate()` call is standalone (`store=False`); without explicit context in the prompt, the model asks for clarification (`E06a` vs `E06b`).
- **Instructions vs. user prompt:** Changing only the `instructions` parameter visibly altered depth, structure, and length (`E02a` beginner `54` output tokens vs. `E02b` CFO `151` output tokens; `E04a` vs. `E04b`).
- **Tokens & pricing:** Recorded real input/output tokens and latency across `E01`–`E12`. Local Ollama execution incurred `$0.00` in API spend; equivalent `gpt-4o-mini` cloud cost was estimated per Page 05 (`$0.15` / 1M input, `$0.60` / 1M output, checked `2026-12-30`), totaling ~`$0.0019` across the 13 live experiment calls.
- **Hallucinations & ambiguity:** On an ambiguous question (`E05`), `qwen2.5:3b` assumed U.S. entity types (`LLC`, `sole proprietorship`) without asking for country first. On a fictional regulation (`E07`), it correctly refused to invent deadlines.
- **Official documentation consulted:** Python `venv`, OpenAI Responses API & pricing docs (`platform.openai.com/pricing`), Streamlit docs, and `pytest` docs (summarized in [`RESEARCH_NOTES_02.md`](../RESEARCH_NOTES_02.md)).

---

### Implementation

- **Minimal V0.1 architecture:**
  - [`app/llm.py`](../app/llm.py): Reusable model-call module (`DEFAULT_INSTRUCTIONS`, `generate(question, instructions=DEFAULT_INSTRUCTIONS, *, client=None)`) using the `openai` SDK (`3.76.1`) Responses API (`client.responses.create`, `store=False`, `max_retries=0`), input length checks (`8000` / `4000`), and `perf_counter()` latency tracking.
  - [`lab.py`](../lab.py): Localhost Streamlit UI (`python -m streamlit run lab.py --server.address 127.0.0.1`) displaying generated text, metadata JSON (`status`, `model`, `input_tokens`, `output_tokens`, `latency_seconds`), incomplete/empty warnings, and sanitized `st.error` messages for `AuthenticationError`, `RateLimitError`, `APITimeoutError`, `ValueError`, and `APIError`.
  - [`tests/test_llm.py`](../tests/test_llm.py): `11` mocked unit and Streamlit `AppTest` UI error-path tests (no live or billed calls).
- **Model ID & configuration:** `qwen2.5:3b` (primary) and `phi4-mini:latest` (`E12` comparison) configured via `.env` (`OPENAI_BASE_URL=http://localhost:11434/v1`, `AI_DEFAULT_MODEL=qwen2.5:3b`, `AI_MAX_OUTPUT_TOKENS=1200`, `AI_REQUEST_TIMEOUT=60`). Supports standard OpenAI keys by leaving `OPENAI_BASE_URL` blank and setting `OPENAI_API_KEY`.
- **Dependencies & setup:** Listed in [`requirements.txt`](../requirements.txt) and [`README.md`](../README.md); `.env` is ignored via [`.gitignore`](../.gitignore) and verified with `git check-ignore .env`.
- **Deviations from proposed stack:**
  1. Used local Ollama (`qwen2.5:3b`, `phi4-mini:latest`) via its OpenAI-compatible `/v1/responses` endpoint (`$0.00` spend) instead of a billed OpenAI API key.
  2. The repository also contains separate early R&D prototype modules (`streamlit_app.py`, `app/main.py`, PostgreSQL/RAG/PDF scripts) from prior exploration; `lab.py` + `app/llm.py` + `tests/test_llm.py` are completely isolated from those prototypes and require no database.

---

### Demonstrated results

- **Automated mocked tests:** `pytest tests/test_llm.py -v` passed **11/11 in 5.33s** (`0` failures, `0` skipped, `0` live API calls).
- **Live smoke test & Page 05 experiments (`E01`–`E12`):** Full records are in [`experiments/experiments_v0_1.md`](../experiments/experiments_v0_1.md).
  - Live `E01`–`E08`, `E11`, `E12` all returned `status="completed"`, real token counts (`33–75` input, `40–565` output), and latencies (`2.721s–13.950s`).
  - Mocked `E09`–`E10` verified blank-input rejection before any provider call and sanitized UI error rendering for all 5 exception classes (plus an observed live `ValueError` screen in `lab.py` when `.env` lacked `AI_DEFAULT_MODEL`).
- **Spend to date:** `$0.00` (local Ollama).

---

### Limitations and risks

1. **Not legal advice / unverified accuracy:** Outputs are informational only; no primary-source verification or legal accuracy guarantee is established in V0.1.
2. **Small local model (`3b`) behavior:** Assumed U.S. entity defaults on an ambiguous question (`E05`) and included general market research under an administration-only instruction (`E04a`).
3. **Ollama `max_output_tokens` status quirk (`E08b`):** When capped at `40` output tokens, Ollama truncated mid-word as expected but still returned `status="completed"` instead of `"incomplete"`.
4. **Premature R&D files in repo:** Prototype FastAPI/PostgreSQL/RAG files exist in the same repo for future exploration and are outside the V0.1 scope.
5. **Localhost only:** No authentication, multi-user isolation, or production deployment is implemented or authorized.

---

### Next recommendation

**Ready for review (progress to AI-R02 upon reviewer acceptance).** All AI-R00 and AI-R01 deliverables—reusable `app/llm.py`, standalone `lab.py`, 11 passing mocked tests, 12 documented experiments (`E01`–`E12`), `.env.example`, `.gitignore`, and `README.md`—are verified and committed.

---

## Reviewer checklist

- [ ] Clone and follow `README.md` using separate authorized credentials (or local Ollama `OPENAI_BASE_URL`).
- [ ] Confirm real response, metadata, and editable instructions in `lab.py`.
- [ ] Run automated tests (`pytest tests/test_llm.py -v`) with no billed model calls.
- [ ] Verify no secret or sensitive data is committed (`git check-ignore .env`).
- [ ] Check experiment evidence (`experiments/experiments_v0_1.md`), cost observations, and limitations.
- [ ] Verify `lab.py` / `app/llm.py` have no IncorpOS dependencies and run independently of R&D prototypes.
- [ ] Confirm scope is internal only and legal statements are not represented as verified advice.

**Decision:** Accept / Rework / Blocked
**Owner / Date / Notes:** `<REVIEWER_NAME> / <DATE> / <REASON>`

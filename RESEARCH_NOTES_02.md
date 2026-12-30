# 02 — Research and Learning Notes (Practical Fundamentals)

**Project:** `ai-advisors-lab`
**Local Model Stack:** Ollama (`qwen2.5:3b` for chat, `nomic-embed-text` for embeddings)
**Scope:** Practical observations and micro-experiments completed before PoC V0.1 submission.

---

## 1. Required Fundamentals (8 Topics)

| Topic | What I Learned | What I Tried & Observed in `ai-advisors-lab` |
| :--- | :--- | :--- |
| **LLM basics** | LLMs generate probable next tokens from input context; fluent, confident prose is **not** evidence. | Asked *AI Startup Lawyer* a Wyoming filing deadline without a grounded document: the model produced fluent advice, but without a primary statute/PDF citation it cannot be treated as verified fact. |
| **Model API** | An API call sends `model` + `messages` over HTTP and receives generated text + usage metadata, keeping model execution decoupled from the UI. | Sent `POST http://localhost:11434/api/chat` via `app/services/ollama.py` (`qwen2.5:3b`) and verified a structured JSON response (`message.content`, `prompt_eval_count`, `eval_count`, `eval_duration`). |
| **Instructions** | System instructions (`role: "system"`) control persona, tone, and constraints separately from the user's question (`role: "user"`). | Tested default `PROMPTS["lawyer"]` vs. overriding **Optional editable system instructions** in `app_pages/advisors.py` (e.g., `"Answer in 2 bullets and refuse to guess dates"`). Output format and strictness changed immediately while the user question stayed identical. |
| **Tokens** | Inputs (system + history + question) and outputs are measured in sub-word tokens that govern context limits, latency, and API cost. | Observed Ollama logs and live telemetry in `/api/chat/stream`: a 38-page IRS Bulletin chunk (~900–1,200 chars) used `268–276` tokens (`truncated = 0`), and a short Q&A turn used `42` prompt tokens + `34` output tokens. |
| **Pricing** | Hosted APIs bill per 1M input/output tokens (with cached input discounts); local Ollama costs `$0.00` in API fees. | Estimated a 1,000-call workload (`1,000` input + `400` output tokens per turn) using OpenAI `gpt-4o-mini` rates (`$0.15` / 1M input, `$0.075` / 1M cached input, `$0.60` / 1M output): `1M × $0.15 + 0.4M × $0.60 = $0.39` uncached (vs. `$0.00` local API fee with `qwen2.5:3b`). |
| **Conversation context** | Model APIs are stateless; a new request does not remember prior turns unless earlier messages are re-sent in the payload. | Sent *"What about the fee for that?"* with no `conversation_id` (model lacked context and asked for clarification) vs. continuing an active `conversation_id` where `hist[-10:]` is appended (model answered in context). |
| **Hallucinations** | Models can fabricate form numbers, statutes, or deadlines when evidence is missing. | Tested an ungrounded/fake prompt (*"What is Wyoming IRS Form 9999-X?"*) and confirmed why system guardrails + citation checks are required so the assistant reports insufficient evidence instead of inventing a form. |
| **Error handling** | Apps must handle empty input, bad config, timeouts, auth/rate-limit errors, and provider downtime without exposing secrets. | Verified `ChatRequest` rejects empty input (`422`), missing `.env` `DATABASE_URL` fails fast at startup, stopped Ollama raises `503` cleanly in Streamlit, and `tests/test_streamlit_app.py` tests mocked provider failures without live/billed calls. |

---

## 2. Lightweight Product Observation (4 Useful Behaviors)

1. **ChatGPT & Claude (Instruction separation & structure):** Separating system instructions from user queries yields consistent, scannable output (headings, checklists, and clear disclaimers) rather than unstructured prose.
2. **Perplexity & NotebookLM (Source-grounded citations):** Inline citation chips linked to the exact retrieved passage let users verify every claim immediately instead of trusting fluent text.
3. **Harvey (Professional specialization & scope guardrails):** Legal assistants should distinguish general regulatory information from licensed legal advice and ask for missing jurisdiction before answering.
4. **doola (Founder-oriented positioning):** Turning compliance rules (Wyoming LLC formation, EIN, Form 5472) into concrete, chronological action items and deadlines is far more actionable for founders than raw statutory summaries.

---

## 3. Model Configuration Record (Page 03)

| Model ID | Provider / Docs | Options Used | Input / Output Rates | Date Checked |
| :--- | :--- | :--- | :--- | :--- |
| `qwen2.5:3b` | Local Ollama (`/api/chat`) | Default chat parameters; `stream=true/false` | `$0.00` (local execution) | 2026-12-30 |
| `nomic-embed-text` | Local Ollama (`/api/embed`) | 768-dim embeddings | `$0.00` (local execution) | 2026-12-30 |
| `gpt-4o-mini` *(cost reference)* | OpenAI API (`platform.openai.com/pricing`) | `AI_MAX_OUTPUT_TOKENS=1200`, `AI_REQUEST_TIMEOUT=60`, `store=False` where supported | `$0.15` / 1M input (`$0.075` cached), `$0.60` / 1M output | 2026-12-30 |

## 4. Official Starting Points Used

- Python Virtual Environments (`venv`), FastAPI, Streamlit, and Pytest (`pytest -v` with mocked SDK/HTTP clients)
- OpenAI API Quickstart & Pricing Reference (used for token-rate cost estimation alongside local Ollama execution)

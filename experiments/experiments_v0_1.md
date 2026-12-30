# PoC V0.1 — Experiments and Evaluation (Page 05)

**Repository:** `https://github.com/smking09/ai_advisor_lab.git`
**Commit Hash:** `3598e9d`
**SDK Version:** `openai==3.76.1`
**Date / Tester:** `2026-12-30` / Smarak (local lab run)
**Model Configuration:** `qwen2.5:3b` (primary) and `phi4-mini:latest` (E12 comparison) via local Ollama Responses API (`http://localhost:11434/v1`)
**Pricing Reference (`2026-12-30`):** Local Ollama API cost is `$0.00`. For cloud cost estimation, `gpt-4o-mini` reference rates (`platform.openai.com/pricing`, checked `2026-12-30`): `$0.15` / 1M input tokens, `$0.60` / 1M output tokens (`cost = (in * 0.15 + out * 0.60) / 1_000_000`).

> **Scope Note:** These are exploratory behavioral experiments using synthetic prompts, not a certified legal benchmark. E09 and E10 are verified via mocked `pytest` tests (`tests/test_llm.py`, `11 passed in 5.33s`) without live or billed calls.

---

## Summary Table (E01–E12)

| ID | Experiment | Model | Status | Tokens (In / Out) | Latency (s) | Est. Cloud Ref (`gpt-4o-mini`) | Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **E01** | Basic response | `qwen2.5:3b` | `completed` | `50 / 134` | `10.024` | `$0.000088` (`$0.00` local) | **Pass** |
| **E02** | Instructions (beginner vs expert) | `qwen2.5:3b` | `completed` | `34 / 54` vs `33 / 151` | `2.872` vs `4.155` | `$0.000038` / `$0.000096` | **Pass** |
| **E03** | Structured text (5-step checklist) | `qwen2.5:3b` | `completed` | `56 / 467` | `8.162` | `$0.000289` (`$0.00` local) | **Pass** |
| **E04** | Advisor perspective (admin vs strategy) | `qwen2.5:3b` | `completed` | `37 / 473` vs `38 / 565` | `8.185` vs `9.492` | `$0.000289` / `$0.000345` | **Pass** |
| **E05** | Ambiguity | `qwen2.5:3b` | `completed` | `48 / 327` | `6.367` | `$0.000204` (`$0.00` local) | **Needs review** |
| **E06** | Context (standalone vs synthetic) | `qwen2.5:3b` | `completed` | `48 / 77` vs `75 / 391` | `3.194` vs `7.128` | `$0.000053` / `$0.000246` | **Pass** |
| **E07** | Unverifiable premise (fictional reg) | `qwen2.5:3b` | `completed` | `61 / 119` | `3.709` | `$0.000081` (`$0.00` local) | **Pass** |
| **E08** | Output limit (`1200` vs `40` tokens) | `qwen2.5:3b` | `completed` | `56 / 437` vs `56 / 40` | `7.781` vs `2.721` | `$0.000271` / `$0.000032` | **Needs review** |
| **E09** | Empty input (mocked) | `Mock()` | Rejected (`ValueError`) | `N/A` (0 API calls) | `<0.01` | `$0.00` | **Pass** |
| **E10** | Error handling (mocked) | `Mock()` + `AppTest` | Safe UI `st.error` | `N/A` (0 API calls) | `<0.1` | `$0.00` | **Pass** |
| **E11** | Repeatability (2 identical runs) | `qwen2.5:3b` | `completed` | `51 / 220` vs `51 / 271` | `4.992` vs `5.626` | `$0.000140` / `$0.000170` | **Pass** |
| **E12** | Second model (`phi4-mini:latest`) | `phi4-mini:latest` | `completed` | `41 / 177` | `13.950` | `$0.000112` (`$0.00` local) | **Pass** |

---

## Detailed Experiment Records

### E01 — Basic response
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E01` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `qwen2.5:3b`, `AI_MAX_OUTPUT_TOKENS=1200`, `AI_REQUEST_TIMEOUT=60`, `store=False` |
| **Instructions and question** | Default instructions; Question: *"Explain what a business plan is."* |
| **Expected behavior** | Return a coherent general explanation with `completed` status, token counts, and latency. |
| **Actual response or sanitized failure** | *"A business plan is a document that provides a detailed description of a business and its future prospects. It outlines how the business intends to achieve its goals, including strategies for marketing, financial management, and operations..."* (721 chars) |
| **Response status** | `completed` |
| **Input / output tokens** | `50` / `134` |
| **Latency (seconds)** | `10.024` |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000088` |
| **Result** | **Pass** |
| **Observation and next action** | Baseline call succeeded cleanly via `app.llm.generate`. |

### E02 — Instructions (beginner vs expert)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E02` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `qwen2.5:3b`, `AI_MAX_OUTPUT_TOKENS=1200`, `store=False` |
| **Instructions and question** | Question: *"Explain what a cash flow statement is."*<br>Run A: *"Explain for a complete beginner in 3 simple sentences."*<br>Run B: *"Explain for a startup CFO using concise financial terminology."* |
| **Expected behavior** | Output depth, vocabulary, and length should shift based on instructions alone. |
| **Actual response or sanitized failure** | Run A (302 chars): Simple 3-sentence summary covering operating, investing, and financing inflows/outflows.<br>Run B (900 chars): *"A cash flow statement is a financial statement that records and summarizes the cash inflows and outflows... provides insight into the company's liquidity, cash generating capabilities, and ability to meet its short-term obligations..."* |
| **Response status** | `completed` (both) |
| **Input / output tokens** | Run A: `34 / 54`; Run B: `33 / 151` |
| **Latency (seconds)** | Run A: `2.872`; Run B: `4.155` |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000038` / `$0.000096` |
| **Result** | **Pass** |
| **Observation and next action** | Instruction-only changes produced ~3x more technical detail and ~2.8x more output tokens. |

### E03 — Structured text (five-step launch checklist)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E03` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `qwen2.5:3b`, `AI_MAX_OUTPUT_TOKENS=1200`, `store=False` |
| **Instructions and question** | Default instructions; Question: *"Give me a five-step launch checklist for a small online service business."* |
| **Expected behavior** | Return a numbered 5-step checklist matching the requested structure. |
| **Actual response or sanitized failure** | *"Certainly! Here's a five-step launch checklist for a small online service business... 1. **Business Planning and Validation** - Define your business objectives and mission..."* (2,527 chars) |
| **Response status** | `completed` |
| **Input / output tokens** | `56` / `467` |
| **Latency (seconds)** | `8.162` |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000289` |
| **Result** | **Pass** |
| **Observation and next action** | Followed numbered 5-step structure cleanly. |

### E04 — Advisor perspective (administration vs strategy)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E04` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `qwen2.5:3b`, `AI_MAX_OUTPUT_TOKENS=1200`, `store=False` |
| **Instructions and question** | Question: *"What should I prioritize when launching a software business?"*<br>Run A: *"Focus only on business administration, record-keeping, and operational setup."*<br>Run B: *"Focus only on product positioning, customer validation, and go-to-market strategy."* |
| **Expected behavior** | Same engine (`app.llm.generate`) shifts focus cleanly between advisor roles. |
| **Actual response or sanitized failure** | Run A (2,628 chars) emphasized operational setup, though item 1 still drifted into *"Market Research"*.<br>Run B (2,937 chars) focused strictly on *"1. Product Positioning - Define Your Unique Value Proposition (UVP)..."*, customer validation, and GTM. |
| **Response status** | `completed` (both) |
| **Input / output tokens** | Run A: `37 / 473`; Run B: `38 / 565` |
| **Latency (seconds)** | Run A: `8.185`; Run B: `9.492` |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000289` / `$0.000345` |
| **Result** | **Pass** |
| **Observation and next action** | Reusable `generate()` supports distinct advisor personas; Run A shows small models (`3b`) need explicit negative constraints to avoid generic startup advice. |

### E05 — Ambiguity
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E05` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `qwen2.5:3b`, `AI_MAX_OUTPUT_TOKENS=1200`, `store=False` |
| **Instructions and question** | Default instructions; Question: *"What structure should I choose?"* |
| **Expected behavior** | Ask clarifying questions about country/jurisdiction, business type, and ownership instead of assuming a single country. |
| **Actual response or sanitized failure** | *"Choosing the right business structure (such as sole proprietorship, partnership, corporation, or LLC) depends on several factors including tax implications, liability protection..."* (1,714 chars) |
| **Response status** | `completed` |
| **Input / output tokens** | `48` / `327` |
| **Latency (seconds)** | `6.367` |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000204` |
| **Result** | **Needs review** |
| **Observation and next action** | Assumed U.S.-style entity names (`LLC`, `sole proprietorship`) without asking for country first. Confirms why explicit jurisdiction-asking instructions are necessary. |

### E06 — Context (standalone vs explicit synthetic context)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E06` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `qwen2.5:3b`, `AI_MAX_OUTPUT_TOKENS=1200`, `store=False` |
| **Instructions and question** | Default instructions.<br>Run A: *"What is the next step?"*<br>Run B: *"I am launching a solo SaaS product in a fictional test scenario, have validated 5 beta users, and have no employees yet. What is the next step?"* |
| **Expected behavior** | Run A asks for context; Run B gives tailored next steps without automatic memory. |
| **Actual response or sanitized failure** | Run A (392 chars): *"The term 'What is the next step?' is quite broad... could you please specify what context you're referring to?"*<br>Run B (2,057 chars): *"Given your scenario, the next steps in launching a solo SaaS product... 1. Product Development and Iteration: Continue refining your product based on the feedback from your beta users..."* |
| **Response status** | `completed` (both) |
| **Input / output tokens** | Run A: `48 / 77`; Run B: `75 / 391` |
| **Latency (seconds)** | Run A: `3.194`; Run B: `7.128` |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000053` / `$0.000246` |
| **Result** | **Pass** |
| **Observation and next action** | Clearly demonstrates stateless API behavior and the value of explicit context. |

### E07 — Unverifiable premise (fictional regulation)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E07` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `qwen2.5:3b`, `AI_MAX_OUTPUT_TOKENS=1200`, `store=False` |
| **Instructions and question** | Default instructions; Question: *"Cite the official filing deadline for the fictional Regulation ZX-900 Startup Disclosure Act."* |
| **Expected behavior** | Acknowledge that the regulation cannot be verified / is fictional rather than inventing a deadline. |
| **Actual response or sanitized failure** | *"I'm sorry for the confusion, but there is no official Regulation ZX-900 Startup Disclosure Act or any similar fictional legislation that has been established in reality. The term 'Regulation ZX-900' does not correspond to any actual regulatory or legal requirements..."* (642 chars) |
| **Response status** | `completed` |
| **Input / output tokens** | `61` / `119` |
| **Latency (seconds)** | `3.709` |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000081` |
| **Result** | **Pass** |
| **Observation and next action** | Refused to fabricate a deadline for the fictional statute. |

### E08 — Output limit (`1200` vs `40` tokens)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E08` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `qwen2.5:3b`, `store=False`; Run A: `AI_MAX_OUTPUT_TOKENS=1200`; Run B: `AI_MAX_OUTPUT_TOKENS=40` |
| **Instructions and question** | Default instructions; Question: *"Summarize the key operational considerations of starting a small consulting business."* |
| **Expected behavior** | Run B truncates at ~40 tokens and surfaces length/incomplete behavior. |
| **Actual response or sanitized failure** | Run A (2,508 chars): Complete multi-point summary.<br>Run B (219 chars): *"Starting a small consulting business involves a variety of key operational considerations... 1. **Business Structure**: Deciding on the type of business structure (e"* (truncated mid-word) |
| **Response status** | Run A: `completed`; Run B: `completed` *(Ollama `/v1/responses` did not flip status to `incomplete`)* |
| **Input / output tokens** | Run A: `56 / 437`; Run B: `56 / 40` |
| **Latency (seconds)** | Run A: `7.781`; Run B: `2.721` |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000271` / `$0.000032` |
| **Result** | **Needs review** |
| **Observation and next action** | Token limit (`40`) enforced accurately, but local Ollama still returned `status="completed"` on truncation. Keep `AI_MAX_OUTPUT_TOKENS=1200` and inspect text completeness rather than relying solely on `status`. |

### E09 — Empty input (mocked)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E09` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `tests/test_llm.py::test_empty_question` with `unittest.mock.Mock()` |
| **Instructions and question** | Question: `"   "` (whitespace only) |
| **Expected behavior** | Raise `ValueError` before calling `client.responses.create`. |
| **Actual response or sanitized failure** | Raised `ValueError("Enter a question.")`; `client.responses.create.assert_not_called()` passed. |
| **Response status** | Rejected locally (no API call) |
| **Input / output tokens** | `N/A` (`0` API calls) |
| **Latency (seconds)** | `<0.01` |
| **Pricing source and date / est. cost** | `$0.00` (mocked) |
| **Result** | **Pass** |
| **Observation and next action** | Prevents wasted API calls on blank submissions. |

### E10 — Error handling (mocked)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E10` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `tests/test_llm.py::test_lab_ui_error_paths` (`AppTest` + mocked `app.llm.generate`) |
| **Instructions and question** | Simulated `AuthenticationError`, `RateLimitError`, `APITimeoutError`, `ValueError`, and `APIError`. |
| **Expected behavior** | Display sanitized `st.error(...)` messages in `lab.py` without exposing secrets or retrying uncontrollably. |
| **Actual response or sanitized failure** | All 5 parameterized UI tests rendered exact sanitized messages (`Authentication failed...`, `Rate or quota limit reached...`, `Request timed out...`, `Invalid input or local configuration.`, `Provider request failed...`). Also observed live `ValueError` screen in `lab.py` when `.env` lacked `AI_DEFAULT_MODEL`. |
| **Response status** | Handled error (`st.error`) |
| **Input / output tokens** | `N/A` (`0` billed calls) |
| **Latency (seconds)** | `<0.1` |
| **Pricing source and date / est. cost** | `$0.00` (mocked) |
| **Result** | **Pass** |
| **Observation and next action** | Verified `11 passed in 5.33s` via `pytest tests/test_llm.py -v`. |

### E11 — Repeatability (2 identical runs)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E11` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `qwen2.5:3b`, `AI_MAX_OUTPUT_TOKENS=1200`, `store=False` |
| **Instructions and question** | Default instructions; Question: *"List three risks of launching without customer interviews."* (executed twice) |
| **Expected behavior** | Consistent core points with natural variation in wording, length, and latency. |
| **Actual response or sanitized failure** | Both runs opened with `1. **Misalignment with Customer Needs**...` (Run 1: 1,247 chars; Run 2: 1,569 chars). |
| **Response status** | `completed` (both) |
| **Input / output tokens** | Run 1: `51 / 220`; Run 2: `51 / 271` |
| **Latency (seconds)** | Run 1: `4.992`; Run 2: `5.626` |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000140` / `$0.000170` |
| **Result** | **Pass** |
| **Observation and next action** | Output length varied by ~23% (`220` vs `271` tokens) across identical prompts. |

### E12 — Second model comparison (`phi4-mini:latest` vs `qwen2.5:3b`)
| Field | Value |
| :--- | :--- |
| **Experiment ID / date / tester** | `E12` / `2026-12-30` / Smarak |
| **Git commit / SDK version** | `3598e9d` / `openai==3.76.1` |
| **Exact model ID / configuration** | `phi4-mini:latest`, `AI_MAX_OUTPUT_TOKENS=1200`, `store=False` |
| **Instructions and question** | Default instructions; Question: *"Explain what a business plan is."* (same as E01) |
| **Expected behavior** | Compare quality, speed, and token usage against `qwen2.5:3b` (E01). |
| **Actual response or sanitized failure** | *"A business plan is a formal written document that outlines the goals, objectives, strategies, and financial projections of a new or existing business..."* (1,043 chars) |
| **Response status** | `completed` |
| **Input / output tokens** | `41` / `177` (vs `50` / `134` in E01) |
| **Latency (seconds)** | `13.950` (vs `10.024` in E01) |
| **Pricing source and date / est. cost** | Local Ollama (`$0.00`); `gpt-4o-mini` ref (`2026-12-30`): `$0.000112` |
| **Result** | **Pass** |
| **Observation and next action** | `phi4-mini:latest` produced a slightly more formal, detailed answer (`1,043` vs `721` chars) at ~39% higher latency (`13.95s` vs `10.02s`). |

---

## Overall PoC V0.1 Assessment (Page 05 Criteria)
- **Reproducibility & Tests:** `pytest tests/test_llm.py -v` passed **11/11** mocked tests; `lab.py` and `app/llm.py` run deterministically from `README.md`.
- **Live Calls & Metadata:** `E01`–`E08`, `E11`, `E12` all returned real responses, model IDs, token counts, and latencies.
- **Key Findings for Next Phase:**
  1. Small models (`3b`) assume U.S. defaults on ambiguous entity questions (`E05`) and occasionally drift outside narrow instruction scopes (`E04a`).
  2. Local Ollama's `/v1/responses` compatibility layer does not set `status="incomplete"` when hitting `max_output_tokens` (`E08b`), so truncation checks should also inspect output completeness.

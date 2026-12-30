# AI Advisors Lab

Local AI-powered workspace supporting **AI Startup Lawyer** (general formation and regulatory information — not licensed legal advice), **AI Cofounder**, and **AI PA**, built with **Streamlit**, **FastAPI**, **PostgreSQL**, and **Ollama** (`qwen2.5:3b` + `nomic-embed-text`).

> **Disclaimer:** Model outputs are informational only and are **not** verified legal advice. Do not use with real customer data or unreviewed legal decisions.

---

## 1. Prerequisites

- **Python 3.11+** (tested on Python 3.14)
- **PostgreSQL** running locally (optional `pgvector` extension; falls back to `JSONB` automatically)
- **Ollama** running locally (`ollama serve`) with models pulled:
  ```bash
  ollama pull qwen2.5:3b
  ollama pull nomic-embed-text
  ```
- *(Optional)* **Tesseract OCR** binary on `PATH` for scanned PDF fallback.

---

## 2. Local Setup

### Windows (PowerShell)
```powershell
git clone https://github.com/smking09/ai_advisor_lab.git
cd ai_advisor_lab

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

Copy-Item .env.example .env
# Edit .env with your local PostgreSQL password, model IDs, and API key (if used)
git check-ignore .env
```

### macOS / Linux (bash/zsh)
```bash
git clone https://github.com/smking09/ai_advisor_lab.git
cd ai_advisor_lab

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env with your local PostgreSQL password, model IDs, and API key (if used)
git check-ignore .env
```

---

## 3. Running the Application

### Option A: Minimal PoC V0.1 (`lab.py` — Page 04)
```bash
python -m streamlit run lab.py --server.address 127.0.0.1
```

### Option B: Full Multi-Advisor App (`streamlit_app.py` + FastAPI)
Start the **FastAPI backend** (bound to localhost) in Terminal 1:
```bash
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Start the **Streamlit multipage UI** (bound to localhost) in Terminal 2:
```bash
streamlit run streamlit_app.py --server.address 127.0.0.1 --server.port 8501
```

Open:
- **Streamlit UI:** `http://localhost:8501`
- **API Docs:** `http://localhost:8000/docs`
- **Health Check:** `http://localhost:8000/health`

---

## 4. Optional: Build & Evaluate the Wyoming LLC + IRS Knowledge Base

```bash
python scripts/run_wyoming_irs_pipeline.py --step all --count 12 --questions 5
```

---

## 5. Running Automated Tests (No Live API / No Billed Calls)

All unit, parser, extractor, and Streamlit `AppTest` checks mock external SDK/HTTP calls:

```bash
pytest -v
```

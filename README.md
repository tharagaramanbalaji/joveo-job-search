# Talent Market Scout Agent

A human-in-the-loop LangGraph agent that turns a hiring request into an evidence-backed talent market brief from real job postings.

> Work in progress. A full README with architecture, sample runs and known limitations will follow in Phase 8. See `docs/PHASE0_ANALYSIS.md` and `docs/DECISIONS.md` for the plan.

## Setup (development)

Requires Python 3.12 and Node 22.

```powershell
copy .env.example .env    # then fill in GOOGLE_API_KEY, ADZUNA_APP_ID, ADZUNA_APP_KEY (JOOBLE_API_KEY optional backup)
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m scripts.check_llm   # verifies the Gemini key and models
.venv\Scripts\python -m scripts.check_jobs --provider adzuna   # ONE real Adzuna call, then cached
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

```powershell
cd frontend
npm install
npm run dev               # http://localhost:5173, proxies /api to :8000
```

Jobs data by [Adzuna](https://www.adzuna.in) (primary) and [Jooble](https://jooble.org) (optional backup).

**Adzuna free tier:** new keys allow 25 calls in total. The agent counts real calls in `backend/.cache/usage.json`, stops at `ADZUNA_CALL_BUDGET`, and replays repeated searches from a local cache.

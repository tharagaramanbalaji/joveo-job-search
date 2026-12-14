# Decision Log

| # | Date | Decision | Reason | Status |
|---|---|---|---|---|
| D1 | 2026-12-14 | Use a deterministic LangGraph workflow with bounded LLM tasks; no multi-agent setup | Agreed in the handoff; the assignment grades graph-level routing | Agreed |
| D2 | 2026-12-14 | The LLM chooses the tool-call arguments (titles, pages, radius) inside the fetch node; the graph caps the calls and decides the rounds | Meets "model decides how to use the tools" while keeping the bound | Proposed |
| D3 | 2026-12-14 | Broadening stays inside the requested city: title variants, then date range, then Adzuna `distance` radius | Handoff geographic rule plus the assignment's "broaden" step | Proposed |
| D4 | 2026-12-14 | The LLM extracts per-posting facts; Python computes every statistic | Traceability of every number | Agreed |
| D5 | 2026-12-14 | At most 2 clarification rounds, then proceed with assumptions recorded in the run notes | Covers the "vague answer" edge case without an infinite loop | Proposed |
| D6 | 2026-12-14 | Jobs API is Adzuna; the UI and report carry an Adzuna attribution | Recommended by the assignment; required by Adzuna's terms | Pending live check (India) |
| D8 | 2026-12-14 | LLM: Claude via langchain-anthropic (Sonnet for reasoning and the brief, Haiku for batch extraction) | User choice | Agreed |
| D9 | 2026-12-14 | Frontend: React + Vite + TypeScript + Tailwind; backend: FastAPI | User choice | Agreed |
| D10 | 2026-12-14 | Git-ignore `.claude/` and `skills-lock.json` | Keep the public repo focused | Agreed |
| D11 | 2026-12-14 | Pin exact backend versions (langgraph 1.3.3, langchain-core 1.9.4, langchain-anthropic 1.9.1); venv + requirements.txt | Reviewers can reproduce; uv not installed | Agreed |
| D12 | 2026-12-14 | LLM-written schemas (`RequestInterpretation`, `RelevanceBatchResult`, `SkillBatchResult`, `BriefNarrative`) are kept separate from Python-computed ones (`schemas/analysis.py`) | The LLM cannot emit a statistic; `MarketBrief` is assembled in Python | Agreed |
| D13 | 2026-12-14 | State reducers: `merge_by_key` for postings/relevance, `operator.add` for logs and `Send` results | Retry rounds can't double count; parallel batches combine safely | Agreed |
| D7 | 2026-12-14 | Copy the Incubyte project's `.claude/skills` (41), agents and impeccable hooks into this project | User request | Done |

## Status
- **Completed:** Phase 0, Phase 1 (foundation; 16 tests passing)
- **Remaining:** Phases 2–8
- **Known bugs:** none
- **Technical risks:** Adzuna India coverage and rate limits not yet verified live

## Commands
- Backend tests: `cd backend; .venv\Scripts\python -m pytest`
- Backend server: `cd backend; .venv\Scripts\python -m uvicorn app.main:app --reload --port 8000`
- Frontend: `cd frontend; npm run dev` (port 5173)
- **Open decisions:** none. Waiting on the user's Adzuna and Anthropic keys in `.env`

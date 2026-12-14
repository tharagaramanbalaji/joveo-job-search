# Decision Log

| # | Date | Decision | Reason | Status |
|---|---|---|---|---|
| D1 | 2026-12-14 | Use a deterministic LangGraph workflow with bounded LLM tasks; no multi-agent setup | Agreed in the handoff; the assignment grades graph-level routing | Agreed |
| D2 | 2026-12-14 | The LLM chooses the tool-call arguments (titles, pages, radius) inside the fetch node; the graph caps the calls and decides the rounds | Meets "model decides how to use the tools" while keeping the bound | Implemented (Phase 3) |
| D3 | 2026-12-14 | Broadening stays inside the requested city: new related titles (model-chosen) and a date window that doubles per retry (30 → 60 → 90 days). The `distance` radius is **not** used | Adzuna's radius returns nearby towns (e.g. Hosur for Bangalore), which breaks the handoff's "never leave the city" rule; every posting also passes a strict city filter | Implemented (Phase 3, revised) |
| D4 | 2026-12-14 | The LLM extracts per-posting facts; Python computes every statistic | Traceability of every number | Agreed |
| D5 | 2026-12-14 | At most 2 clarification rounds, then proceed with assumptions recorded in the run notes | Covers the "vague answer" edge case without an infinite loop | Implemented (Phase 2) |
| D6 | 2026-12-14 | Jobs API is Adzuna; the UI and report carry an Adzuna attribution | Recommended by the assignment; required by Adzuna's terms | Pending live check (India) |
| D8 | 2026-12-14 | ~~LLM: Claude via langchain-anthropic~~ Superseded by D20 | User has no Anthropic key | Superseded |
| D9 | 2026-12-14 | Frontend: React + Vite + TypeScript + Tailwind; backend: FastAPI | User choice | Agreed |
| D10 | 2026-12-14 | Git-ignore `.claude/` and `skills-lock.json` | Keep the public repo focused | Agreed |
| D11 | 2026-12-14 | Pin exact backend versions (langgraph 1.3.3, langchain-core 1.9.4, langchain-anthropic 1.9.1); venv + requirements.txt | Reviewers can reproduce; uv not installed | Agreed |
| D12 | 2026-12-14 | LLM-written schemas (`RequestInterpretation`, `RelevanceBatchResult`, `SkillBatchResult`, `BriefNarrative`) are kept separate from Python-computed ones (`schemas/analysis.py`) | The LLM cannot emit a statistic; `MarketBrief` is assembled in Python | Agreed |
| D13 | 2026-12-14 | State reducers: `merge_by_key` for postings/relevance, `operator.add` for logs and `Send` results | Retry rounds can't double count; parallel batches combine safely | Agreed |
| D14 | 2026-12-14 | Python guards run after the LLM interpretation: a missing role or location always triggers a question; a region without a city needs one answered round; once the question budget is spent, never ask again | The LLM cannot invent mandatory information; a test caught an unbounded loop before this rule existed | Implemented |
| D15 | 2026-12-14 | A whole region (e.g. "All of Texas") is accepted only when the user explicitly chooses it in a clarification answer; the plan records `location_scope="region"` | The assignment allows a whole state; the handoff forbids silently broadening | Implemented |
| D16 | 2026-12-14 | Plan review outcomes: approve, approve with edits (diff recorded), reject with feedback (re-draft, at most 3 times), reject with no feedback (cancel). An invalid payload shows the plan again | Covers the "search-plan rejection or modification" edge case | Implemented |
| D17 | 2026-12-14 | `ScoutRunner` derives status from the checkpoint's real interrupt payload and resumes with `Command(resume=...)` on the same thread | No simulated pauses; the API and tests share one controller | Implemented |
| D18 | 2026-12-14 | A location outside Adzuna's countries (e.g. Tokyo) ends the run with an explanation instead of guessing | Graceful failure instead of garbage | Implemented |
| D19 | 2026-12-14 | LLM calls go through the `StructuredLLM` protocol: up to 2 attempts with the validation error fed back, then a fallback model; nodes catch `LLMError` and degrade (literal reading, role-only plan) | Malformed-output handling (good to have); the graph is testable without an API key | Implemented |
| D20 | 2026-12-14 | LLM: Google Gemini via `langchain-google-genai` (`gemini-flash-latest` for reasoning, `gemini-flash-lite-latest` for extraction; both configurable). Claude stays available via `SCOUT_LLM_PROVIDER=anthropic` | User choice: Gemini key available, free tier. Moving aliases avoid hard-coding a model ID we could not verify | Agreed; model IDs to verify live with `scripts/check_llm.py` |
| D21 | 2026-12-14 | Free-tier guard: `SCOUT_LLM_MAX_CONCURRENCY=2` caps parallel batch calls; SDK retries handle 429s; about 15 LLM calls are budgeted per run | Gemini free-tier quotas are per model, low and change often | Agreed |
| D22 | 2026-12-14 | `search_jobs` exposes only `query`, `page` and `max_days_old` to the model; `where`, `country` and `exclude` are `InjectedToolArg`s filled from the approved plan. The graph validates every model call, applies the round's date window, drops repeats and caps the calls at 6 per round | The model cannot leave the approved location or run unbounded searches | Implemented |
| D23 | 2026-12-14 | If the model gives no usable calls (outage, quota, bad arguments), Python falls back to the plan's titles (page 1 of each, then deeper pages of the core title) and records `source="fallback"` | Retrieval keeps working when the LLM is down | Implemented |
| D24 | 2026-12-14 | Dedupe has two layers: the same Adzuna id (state reducer plus processing) and cross-posts (same normalized employer + title + location; with no employer, a description prefix is added) | Duplicate listings must not count as independent demand | Implemented |
| D25 | 2026-12-14 | Adzuna errors are classified (auth, rate_limit, timeout, server, bad_request, network). Retryable kinds back off exponentially, honouring Retry-After, up to 3 attempts. An auth error stops the round and skips the retries; other failures are logged per call and the round continues | Rate limits, timeouts and errors must not crash the run | Implemented |
| D26 | 2026-12-14 | Until relevance exists (Phase 4), the sufficiency check counts every unique in-scope posting; afterwards it counts only relevant ones (`count_in_scope`) | Lets the retry loop be built and tested now | Interim |
| D7 | 2026-12-14 | Copy the Incubyte project's `.claude/skills` (41), agents and impeccable hooks into this project | User request | Done |

## Status
- **Completed:** Phases 0–3 (foundation, HITL graph, Adzuna retrieval and retry loop); 78 tests passing
- **Remaining:** Phases 4–8 (`analyse` is a placeholder until Phases 4–6)
- **Known bugs:** none
- **Technical risks:** Adzuna India coverage, real field shapes and rate limits not yet verified live (run `scripts.check_adzuna` once keys exist); the Gemini model aliases, free-tier quotas and structured-output behaviour are not yet verified live; prompts are tested only with a scripted LLM so far

## Commands
- Backend tests: `cd backend; .venv\Scripts\python -m pytest`
- Backend server: `cd backend; .venv\Scripts\python -m uvicorn app.main:app --reload --port 8000`
- Frontend: `cd frontend; npm run dev` (port 5173)
- Live checks (need keys): `cd backend; .venv\Scripts\python -m scripts.check_llm` and `.venv\Scripts\python -m scripts.check_adzuna`
- **Open decisions:** none. Waiting on the user's Adzuna and Anthropic keys in `.env`

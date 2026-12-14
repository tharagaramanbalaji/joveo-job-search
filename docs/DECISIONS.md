# Decision Log

| # | Date | Decision | Reason | Status |
|---|---|---|---|---|
| D1 | 2026-12-14 | Use a deterministic LangGraph workflow with bounded LLM tasks; no multi-agent setup | Agreed in the handoff; the assignment grades graph-level routing | Agreed |
| D2 | 2026-12-14 | The LLM chooses the tool-call arguments (titles, pages, radius) inside the fetch node; the graph caps the calls and decides the rounds | Meets "model decides how to use the tools" while keeping the bound | Proposed |
| D3 | 2026-12-14 | Broadening stays inside the requested city: title variants, then date range, then Adzuna `distance` radius | Handoff geographic rule plus the assignment's "broaden" step | Proposed |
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
| D7 | 2026-12-14 | Copy the Incubyte project's `.claude/skills` (41), agents and impeccable hooks into this project | User request | Done |

## Status
- **Completed:** Phase 0, Phase 1 (foundation), Phase 2 (core graph + two HITL pauses); 42 tests passing
- **Remaining:** Phases 3–8 (`fetch_postings` is a placeholder until Phase 3)
- **Known bugs:** none
- **Technical risks:** Adzuna India coverage and rate limits not yet verified live; the Gemini model aliases, free-tier quotas and structured-output behaviour are not yet verified live; prompts are tested only with a scripted LLM so far

## Commands
- Backend tests: `cd backend; .venv\Scripts\python -m pytest`
- Backend server: `cd backend; .venv\Scripts\python -m uvicorn app.main:app --reload --port 8000`
- Frontend: `cd frontend; npm run dev` (port 5173)
- **Open decisions:** none. Waiting on the user's Adzuna and Anthropic keys in `.env`

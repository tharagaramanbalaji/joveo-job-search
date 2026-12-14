# Phase 0: Assignment and Architecture Analysis

Source of truth: *Joveo Talent Market Scout Agent technical assessment* (5-page PDF, read in full on 2026-12-14). The PDF must **not** be committed to the repo (assignment rule).

## 1. Assignment summary

Build a human-in-the-loop agent with LangGraph and LangChain. It takes a hiring request (role, location and optional details), pauses to ask 1 to 3 clarifying questions when the request is ambiguous, plans a search, and fetches real postings from a jobs API by tool calling. If there are too few postings it broadens the search and fetches again, at most twice. It then analyses demand, pay and skills in batches and writes a structured market brief as JSON and Markdown.

The deadline is 3 days. The deliverables are a public GitHub repo, two sample runs, a one-page write-up and a 2 to 3 minute demo video. In the interview the candidate runs the agent live on a role and location the interviewers choose on the spot.

Evaluation weights:

| Area | Weight |
|---|---|
| Graph architecture and state | 25% |
| Human-in-the-loop and robustness | 20% |
| Output quality (every number traces to real postings) | 20% |
| Prompting and structured output | 15% |
| Code quality and README | 10% |
| Extras | 5% |
| Write-up | 5% |

## 2. Requirement checklist

### Mandatory (minimum bar)
- [ ] `StateGraph` with a typed state schema that can be explained field by field
- [ ] Clarification pause using `interrupt()`, resumed with `Command(resume=...)`
- [ ] Checkpointer (MemorySaver is acceptable) so a run resumes on the same thread
- [ ] Conditional edges for **clarify or skip** and **enough postings or fetch again**
- [ ] Jobs API exposed as a `@tool`, **bound to the model**, with the model deciding how to use it
- [ ] Brief produced through Pydantic structured output, not parsed from free text
- [ ] Dedupe; broaden at most twice, then continue and say so in the brief
- [ ] Analysis of demand (count, recency, top employers), compensation (median and IQR, disclosure share, one currency and period) and skills (counted once per posting, variants merged)
- [ ] Batch the analysis when there are more than 200 postings
- [ ] Brief sections: Summary (2 to 3 sentences); Insights (each with a confidence tag and a posting count); Recommendations (job title, salary band, top skills); Outlook (exactly one of Favourable, Competitive or Hard to fill, with a one-line reason); Run notes (questions and answers, postings analysed, assumptions)
- [ ] Edge cases: more than 200 postings, niche roles or thin locations, a vague request or a vague clarification answer, messy salary data (hourly vs annual, missing), and API rate limits, timeouts and errors
- [ ] Python, LangGraph and LangChain; API keys in `.env`; `.env.example`; no secrets in the repo
- [ ] README (what it does, setup, how to run it, known limitations)
- [ ] `samples/` with a clear run (Data Analyst, Bangalore) and an ambiguous run (Engineer, Texas), each with JSON, Markdown and the questions asked
- [ ] One-page write-up (architecture, HITL, failure modes, what's next)
- [ ] Demo walkthrough video (recorded by the user)
- [ ] Meaningful commit messages and a public repo

### Recommended (good to have)
- [ ] Minimal web UI that handles the pause (planned)
- [ ] Deployed app with a link (optional, Phase 8)
- [ ] Second pause where the user approves or edits the search plan (planned, already in the handoff)
- [ ] Parallel batch analysis with the `Send` API (planned; low cost for skill extraction)
- [ ] Retries or a fallback model on malformed LLM output (planned)

### Stretch
- [ ] LangGraph `Store` that remembers user preferences such as currency (only after everything else works)

## 3. Handoff architecture vs. assignment: conflicts and adjustments

| # | Issue | Resolution |
|---|---|---|
| 1 | **Tool calling.** The assignment wants "the model deciding how to use the tools". The handoff wants the graph to control when the tool runs. | Both hold. A `fetch_postings` node binds `search_jobs` to the LLM. Given the approved plan and the gaps so far, the model emits the tool calls itself: which title variants, pages and radius. The graph executes them with a hard cap on calls per round, and the conditional edge decides whether another round happens. The model chooses **how**; the graph chooses **when** and **how many**. This needs to be explicit in the write-up. |
| 2 | **"Broaden the search"** vs. **"never leave the requested city"** | Broaden within the city: more title variants, a wider date range (30 → 60 → 90 days) and Adzuna's `distance` radius (metro area). Never switch to a different city or the whole country. Disclose this in the run notes. |
| 3 | **"Pass the postings to an LLM and analyse"** vs. **Python computes the statistics** | The LLM extracts per-posting facts (skills, seniority, relevance). Python computes every number. This directly serves "every number traces back to real postings", and we should state it as a design decision. |
| 4 | **More than 200 postings** while the default target is 50 | Make the target configurable. Extraction is batched (15 per batch, run in parallel through `Send`) regardless of volume, so the over-200 path is the same code. Add a test with 250 synthetic postings for the **processing** code only; synthetic data never reaches the real pipeline. |
| 5 | **Outlook definitions refer to "talent supply"**, which job postings cannot measure | A rules engine classifies demand-side proxies such as volume, employer spread, recency, pay disclosure and premium skills. The brief states plainly that this measures demand intensity, not candidate supply. |
| 6 | **A vague answer to a clarifying question** | Loop back to interpretation. Allow at most 2 clarification rounds, then proceed with explicit assumptions recorded in the run notes. |
| 7 | **The brief must contain specific sections** (summary, insights, recommendations, outlook, run notes) | The Pydantic `MarketBrief` mirrors these names exactly. The handoff's richer schema (metadata, retry history, evidence) sits underneath. |
| 8 | **Two interrupts** | Clarification is mandatory and plan approval is recommended. Both use `interrupt()`, and both share one thread ID. |

No handoff decision conflicts with the assignment in a way that requires redesign.

## 4. Recommended stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.12 (installed) | Strongly preferred by the brief |
| Orchestration | `langgraph`, `langchain-core` | Required |
| LLM | **Pending your decision.** Recommended: Claude via `langchain-anthropic` (Sonnet for interpretation and the brief, Haiku for batch extraction) | Reliable structured output and tool calling; tiering keeps cost low |
| Schemas | Pydantic v2 | Required for structured output |
| HTTP | `httpx` with timeouts, plus `tenacity` for backoff on 429/5xx | Simple and well understood |
| API server | FastAPI + uvicorn | Thin layer over the graph: start, resume, status, export |
| Checkpointer | `MemorySaver` (could become `SqliteSaver` later) | Allowed by the brief; loses state on server restart, which is documented |
| Frontend | **Pending your decision.** Recommended: React + Vite + TypeScript + Tailwind | Same stack as your Incubyte project, and the design skills you installed target it |
| Tests | pytest | Unit tests for calculations; graph tests with a fake LLM and fake API |
| Environment | `venv` + `requirements.txt` | `uv` is not installed; keep setup trivial for reviewers |

## 5. Jobs API: Adzuna

**Verified from developer.adzuna.com:**
- Endpoint: `https://api.adzuna.com/v1/api/jobs/{country}/search/{page}`, authenticated with `app_id` and `app_key` query parameters.
- Free key issued on signup with no payment details.
- Per-result fields: `id`, `title`, `company.display_name`, `location.display_name` / `area[]`, `created`, `salary_min`, `salary_max`, `salary_is_predicted`, `contract_time`, `contract_type`, `redirect_url`, `category`, and `description`, which is a **snippet only**.
- Terms: the free tier is for evaluation and personal or academic research. Listings that are displayed **must carry an "Adzuna" attribution link**, so the UI and the report will show "Jobs data by Adzuna". Do not commit cached API responses beyond the sample runs, and keep keys out of the repo.

**Not confirmed from the docs pages; I'll check with one live call once a key exists:**
- India (`in`) support. Adzuna's India site exists, so support is expected.
- Parameters `what_or`, `what_phrase`, `max_days_old`, `distance`, and the `results_per_page` maximum (believed to be 50).
- Rate limits, believed to be about 25 requests per minute and 250 per day on the free tier. We'll budget each run conservatively: at most 3 rounds and at most about 12 calls in total.

**Consequence of snippet-only descriptions:** skill extraction runs on title plus a truncated description, so skill counts undercount. This must be named as a limitation.

Fallback if Adzuna is unusable for India: none is lined up yet. I would raise it with you rather than substitute mock data.

## 6. Proposed repository structure

```
joveo/
├── backend/
│   ├── app/
│   │   ├── config.py           # settings + defaults (target 50, min 30, 30d, 2 retries)
│   │   ├── logging.py
│   │   ├── graph/
│   │   │   ├── state.py        # typed ScoutState
│   │   │   ├── builder.py      # StateGraph, edges, checkpointer
│   │   │   ├── routing.py      # conditional-edge functions (pure, tested)
│   │   │   └── nodes/          # intake, interpret, clarify, plan, approve, fetch, process, relevance, extract, analyse, brief
│   │   ├── tools/adzuna.py     # @tool search_jobs + HTTP client
│   │   ├── processing/         # normalize, dedupe, salary, skills taxonomy
│   │   ├── analysis/           # demand, compensation, skills stats, confidence, outlook rules
│   │   ├── llm/                # model factory, prompts, structured-output schemas, retry/fallback
│   │   ├── report/             # MarketBrief models, markdown renderer
│   │   └── api/                # FastAPI routes: /runs, /runs/{id}/resume, /runs/{id}
│   ├── tests/
│   └── requirements.txt
├── frontend/                   # React + Vite
├── samples/                    # data-analyst-bangalore/, engineer-texas/
├── docs/                       # write-up, decision log, this file
├── .env.example
└── README.md
```

## 7. Implementation roadmap

| Phase | Scope | Exit check |
|---|---|---|
| 1 | Foundation: venv, deps, config, logging, Pydantic schemas, typed state | Imports and schema tests pass |
| 2 | Graph core: interpret → clarify (interrupt) → plan → approve (interrupt), MemorySaver | Tests prove a real pause and resume on the same thread, for clear and ambiguous inputs |
| 3 | Adzuna `@tool`, LLM-driven fetch node, normalize, dedupe, city and date filters, error handling | One live fetch for Data Analyst, Bangalore |
| 4 | Relevance (rules, then LLM for uncertain postings), batched skill extraction through `Send`, taxonomy, batch failure isolation | Batch-failure and invalid-ID tests |
| 5 | Salary normalization and stats, demand, skills frequency, confidence, outlook rules | Unit tests for every calculation |
| 6 | `MarketBrief` assembly, LLM narrative constrained to computed facts, Markdown renderer from the same object | JSON and MD agree; evidence IDs validated |
| 7 | FastAPI + React UI: intake, clarify, plan review, progress, report, export | Manual run through both demo flows |
| 8 | Edge-case tests, two sample runs, README, write-up, demo script, optional deploy | Full checklist ticked |

This follows the brief's Day 1 to Day 3 plan: phases 1 to 3 cover Day 1, 4 to 6 cover Day 2, and 7 to 8 cover Day 3.

## 8. Risks and unresolved decisions

**Risks**
1. Adzuna India coverage and the date range. The volume for Bangalore is unknown until a live call. "Bangalore" vs. "Bengaluru" may need both spellings.
2. Snippet-only descriptions make skill counts weaker. This is disclosed as a limitation.
3. Free-tier rate limits during a live interview demo. Budget the calls and handle 429 gracefully.
4. Adzuna salaries for India may be mostly *predicted*. Disclosed pay could be thin, which leads to low salary confidence. That is correct behaviour, but it must be presented well.
5. MemorySaver loses paused runs if the server restarts. That is acceptable but documented; SqliteSaver is a cheap upgrade.
6. Three-day scope. The UI and extras must not crowd out the mandatory core.

**Decisions needed from you**
1. **LLM provider and models.** This affects cost and needs your API key.
2. **Adzuna `app_id` and `app_key`.** Please register at developer.adzuna.com and put them in `.env`. I never see or commit them.
3. **Frontend stack.** React + Vite (recommended) or a lighter alternative.
4. **What to commit.** The 30 MB of copied `.claude/skills` and the hook settings are local tooling. I recommend git-ignoring `.claude/` and `skills-lock.json` in the public repo.

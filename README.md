# Talent Market Scout Agent

A human-in-the-loop LangGraph agent that turns a hiring request ("Data Analyst in Bangalore", "find engineers in Texas") into an evidence-backed talent market brief built from live job postings.

It asks a clarifying question when the request is vague, shows its search plan for approval before fetching anything, searches the Adzuna jobs API through a tool the model calls, and writes a brief (JSON + Markdown) covering demand, pay, skills and a hiring outlook. Every number is computed in Python from listed postings, and every finding carries a confidence level and the postings behind it.

- One-page write-up: [docs/WRITEUP.md](docs/WRITEUP.md)
- Sample runs: [samples/](samples/)
- Decision log (53 decisions with reasons): [docs/DECISIONS.md](docs/DECISIONS.md)

## How it works

```mermaid
flowchart TD
    START([start]) --> intake
    intake -->|request usable| interpret
    intake -->|empty| fail
    interpret -->|vague| clarify
    clarify -->|"interrupt(): user answers"| interpret
    interpret -->|clear, or 2 rounds used| plan
    interpret -->|nothing usable to ask or research| fail
    plan --> approve_plan
    approve_plan -->|"interrupt(): approve / edit"| fetch_postings
    approve_plan -->|revise with feedback| plan
    approve_plan -->|reject| cancel
    fetch_postings --> process_postings --> assess_relevance
    assess_relevance -->|"too few, retries left (max 2)"| broaden_search --> fetch_postings
    assess_relevance -->|enough, or retries used| start_analysis
    assess_relevance -->|nothing relevant| no_data
    start_analysis -->|"Send: one branch per 15 postings"| extract_skill_batch
    extract_skill_batch --> analyse
    start_analysis -->|no postings to read| analyse
    analyse --> write_brief --> END([end])
```

| Step | What happens | Where |
|---|---|---|
| Interpret | Gemini turns the request into role, location, seniority and a list of ambiguities. Python guards stop it inventing a missing role or city. | `graph/nodes/clarification.py` |
| Clarify (pause 1) | `interrupt()` returns up to 3 questions; the run resumes on the same thread with `Command(resume=answers)`. At most 2 rounds. | `clarification.py`, `graph/runner.py` |
| Plan (pause 2) | Gemini proposes title variants and exclusions; dates, targets, retries and currency are set in Python. The user approves, edits or rejects the plan before any API call. | `graph/nodes/planning.py` |
| Search | `search_jobs` is a LangChain `@tool` bound to the model with `bind_tools`; the model picks queries, pages and date range, and code caps the calls per round. Results are normalised and de-duplicated. | `tools/sources.py`, `graph/nodes/retrieval.py` |
| Relevance | Title rules first, then the LLM for unclear postings, each verdict with a reason. Too few relevant postings widens the search (older postings, more titles), at most twice. | `graph/nodes/relevance.py` |
| Skills | Postings are split into batches of 15 and read in parallel with the `Send` API; extracted skills must appear in the posting text. | `graph/nodes/extraction.py` |
| Analyse | Python only: salary normalisation to one currency per year, median and middle-50% range, demand, employers, skills counted once per posting, confidence levels, and a rules-based outlook score. | `analysis/` |
| Brief | Python writes numbered facts; the LLM only rewords them. Wording that adds a number, names another outlook or claims a talent shortage is rejected and replaced with template text. Rendered to JSON and Markdown from one Pydantic model. | `report/`, `graph/nodes/brief.py` |

State is a typed `ScoutState` (`graph/state.py`) with deliberate reducers (merge by posting ID for postings and verdicts; append for logs, search rounds and `Send` results). Runs are checkpointed with `InMemorySaver`, keyed by thread ID.

## Project layout

```
backend/
  app/
    graph/        StateGraph, nodes, routing, runner (start / resume / inspect by thread)
    tools/        Adzuna and Jooble clients, call budget, cache, fallback, the @tool
    processing/   normalisation, de-duplication, location matching, skill taxonomy
    analysis/     salary, demand, skills, confidence, outlook (pure Python)
    report/       facts, brief assembly and checks, Markdown renderer
    schemas/      Pydantic models for every structured input and output
    api/          FastAPI run routes
  scripts/        check_llm, check_jobs, run_sample
  tests/          215 tests (scripted LLM, mocked APIs, real graph and checkpointer)
frontend/         React + Vite + Tailwind web UI
samples/          two recorded runs
docs/             write-up, decision log, phase-0 analysis, graph diagram
```

## Setup

Requires Python 3.12 and Node 22.

```powershell
copy .env.example .env    # add GOOGLE_API_KEY, ADZUNA_APP_ID, ADZUNA_APP_KEY (JOOBLE_API_KEY optional)
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest                       # 215 tests, no keys or network needed
.venv\Scripts\python -m scripts.check_llm            # checks the Gemini key and models
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

```powershell
cd frontend
npm install
npm run dev               # http://localhost:5173 (proxies /api to :8000)
```

On macOS or Linux use `python3.12 -m venv .venv` and `.venv/bin/python`.

### Using it

- **Web UI:** open http://localhost:5173, enter a role and location, answer the question if asked, approve the plan, then read or download the brief. The run ID stays in the URL, so a refresh reopens the run.
- **API:** `POST /api/runs` starts a run; `GET /api/runs/{id}` shows its status and any pending pause; `POST /api/runs/{id}/clarification` and `POST /api/runs/{id}/plan` answer the pauses; `GET /api/runs/{id}/brief.md` and `/brief.json` download the brief. Interactive docs at http://localhost:8000/docs.
- **Command line:** `python -m scripts.run_sample <name> --text "Find engineers in Texas" --answer role="Software Engineer" --answer location=Austin` runs the whole agent and saves it under `samples/<name>/`.

## Samples

| Folder | Request | What it shows |
|---|---|---|
| [samples/data-analyst-bangalore](samples/data-analyst-bangalore) | Data Analyst, Bangalore (clear) | No clarification, straight to plan approval. 25 relevant postings from Adzuna, pay in INR, outlook Competitive (Low confidence). The Adzuna call budget ran out during broadening, and the brief says so. |
| [samples/engineers-texas](samples/engineers-texas) | "Find engineers in Texas" (ambiguous) | The agent asks which engineering discipline and which city (answered: Software Engineer, Austin). 49 relevant postings from Jooble (the fallback source, since the Adzuna budget was used up), pay in USD, outlook Hard to fill (High confidence). |

Each folder has `brief.json`, `brief.md` and `run.json` (the questions asked, the answers given, the plan and every search round). Both runs hit Gemini free-tier rate limits on some calls; the fallbacks used are listed in each brief's run notes. Re-create a sample with `python -m scripts.run_sample` (see Using it above).

## Limits and trade-offs

- **Demand, not supply.** Job postings measure how many employers are hiring. The outlook never claims how many candidates exist.
- **Thin pay and skill data.** Adzuna returns 500-character description snippets and few Indian postings state pay, so pay and skill confidence is often Low. The brief says so instead of padding.
- **API budgets.** New Adzuna keys allow 25 calls in total; the agent counts calls in `backend/.cache/usage.json`, stops at `ADZUNA_CALL_BUDGET`, and replays identical searches from a 72-hour cache. Jooble is a backup source (the current key covers the US site only).
- **Gemini free tier.** Rate limits happen. Every LLM step has a fallback (retry with the validation error, a second model, or Python defaults), so a run degrades instead of failing, and the brief lists what was degraded.
- **Not built:** long-term memory across runs (LangGraph Store) and a hosted deployment. Runs live in memory and are lost when the server restarts.

Jobs data by [Adzuna](https://www.adzuna.in) and [Jooble](https://jooble.org).

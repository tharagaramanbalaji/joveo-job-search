# Talent Market Scout: one-page write-up

## Architecture

A LangGraph `StateGraph` over a typed `ScoutState` runs one hiring request from intake to brief. The model is used only where language understanding is needed: interpreting the request, proposing search titles, choosing searches through a bound `@tool`, judging unclear relevance, extracting skills, and wording the brief. Everything that produces a number is plain Python: salary normalisation (monthly ×12; hourly, weekly and foreign-currency pay excluded rather than converted), medians and quartiles, employer concentration, skill counts (once per posting), confidence levels and the outlook score.

The two routing decisions are conditional edges: *clarify or plan* after interpretation, and *analyse, broaden or stop* after relevance (at most 2 broadenings, each recorded and disclosed in the brief). Skill extraction fans out with `Send`, one branch per 15 postings, and merges through an `operator.add` reducer; branches run concurrently (capped at 2 for the Gemini free tier, configurable), and a 230-posting run is covered by tests. Every LLM call returns a Pydantic model; a failed parse is retried with the validation error, then a fallback model, then a Python default.

The brief is assembled in Python from numbered **facts** (each with its confidence and posting IDs). The LLM may only reword facts: text with a number not present in any fact, a different outlook label, or a claim about candidate supply is rejected, retried once, then replaced with template wording. JSON and Markdown are rendered from the same `MarketBrief`, so they cannot disagree.

## Human in the loop

There are two real pauses, both `interrupt()` with a checkpointer and resumed with `Command(resume=...)` on the same thread:

1. **Clarification.** When the role or place is ambiguous ("engineers", "Texas"), the run pauses with up to 3 questions with suggested answers. The answers go into state and into the next interpretation. After 2 rounds it proceeds with stated assumptions.
2. **Plan approval.** Before any API call the user sees the titles, exclusions, location, date window and retry policy, and can approve, edit (titles, exclusions, window), ask for a revision with feedback, or cancel. Nothing is fetched until approval.

The web UI makes both pauses unmistakable (an amber banner and a "Your turn" step) and keeps the run ID in the URL, so a long run survives a refresh.

## Failure modes and how they are handled

| Failure | Handling |
|---|---|
| Vague or empty request | Clarifying questions; guards stop the model inventing a role or city; empty input fails fast with a reason |
| Too few relevant postings | Broaden (older postings, more titles) up to 2 times; below the minimum, analyse anyway with every confidence lowered one step and the shortfall stated |
| Nothing found / no quota | Stops with `insufficient_data` instead of an empty brief |
| Jobs API errors, rate limits, budget | Retries with backoff; a 25-call Adzuna budget enforced in code; 72-hour response cache; Jooble as fallback where its key works |
| Malformed or unavailable LLM output | Retry with the error, fallback model, Python defaults (for example the plan's titles if tool calling fails); each degradation is listed in the brief's run notes |
| LLM text drifting from the numbers | Grounding check against the facts; rejected text replaced and counted (`narrative_source: llm / mixed / template`) |
| Thin or biased data | Pay from 2 to 4 salaries is shown as a range, not quartiles; Adzuna snippets make skill counts lower bounds; newest-first sampling is not scored as recency; the outlook states it measures demand, not supply |
| Leaking secrets | Keys only in `.env`; logs exclude them; Adzuna's `utm_source=<app_id>` is stripped from every stored URL |

Live runs showed these paths working: a Gemini rate limit during a run fell back to the plan's titles and template wording, and the brief said so; a bug where the API total was scaled by the wrong date window was caught on a live run and fixed with a regression test.

## What's next

1. **Better sources for India.** Adzuna lists far fewer postings than Indian job boards and few state pay; adding a second India-capable source would raise sample sizes and pay confidence.
2. **Long-term memory.** A LangGraph Store keyed by role and city would let repeat requests reuse recent postings, compare against the last brief, and remember a recruiter's preferences.
3. **Persistence and deployment.** Swap `InMemorySaver` for a SQLite or Postgres checkpointer so paused runs survive restarts, then host the API and UI behind authentication with per-user API budgets.
4. **Full posting text.** Skills come from 500-character snippets; fetching full descriptions (where the source's terms allow) would make skill evidence much stronger.
5. **Evaluation.** A small labelled set of postings to measure relevance and skill-extraction accuracy, and tracking of how often brief text is rejected.

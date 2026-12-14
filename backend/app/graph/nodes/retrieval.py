"""Retrieval: LLM-directed tool calls, processing, sufficiency and bounded broadening (Step 3).

Division of control (decision D2):
* The model decides HOW to use ``search_jobs``: which queries, which pages, in what order.
* The graph decides WHEN and HOW MUCH: one model turn per round, a call budget, the date range
  for the round, the injected location, and whether another round happens at all.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError

from app.config import Settings
from app.graph.state import ScoutState
from app.llm.client import StructuredLLM
from app.llm.prompts import FETCH_SYSTEM, FETCH_USER
from app.processing.postings import process_batch
from app.schemas import RunStatus, SearchAttempt, SearchPlan, ToolCallRecord
from app.tools.jobs_base import JobsApiError
from app.tools.sources import SearchJobsArgs, make_search_jobs_tool

log = logging.getLogger(__name__)

MAX_DAYS_CAP = 90


# ---------------------------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------------------------

def days_for_round(plan: SearchPlan, round_no: int) -> int:
    """Round 0 uses the plan's range; each retry doubles it, capped at 90 days."""
    return min(MAX_DAYS_CAP, plan.max_days_old * (2**round_no))


def broadening_notes(plan: SearchPlan, round_no: int) -> list[str]:
    if round_no == 0:
        return []
    before, after = days_for_round(plan, round_no - 1), days_for_round(plan, round_no)
    notes = ["Additional related job titles allowed"]
    if after > before:
        notes.insert(0, f"Date range extended from {before} to {after} days")
    notes.append(f"Location unchanged: {plan.city}")
    return notes


def made_calls(attempts: list[SearchAttempt]) -> set[tuple[str, int, int]]:
    return {(c.query.lower().strip(), c.page, c.max_days_old) for a in attempts for c in a.tool_calls if not c.error}


def describe_history(attempts: list[SearchAttempt]) -> str:
    lines = []
    for a in attempts:
        for c in a.tool_calls:
            outcome = f"error: {c.error}" if c.error else f"{c.returned} returned of {c.total_available} available"
            lines.append(f"- round {a.round}: query='{c.query}' page={c.page} days={c.max_days_old} -> {outcome}")
    return "\n".join(lines) or "(none)"


def select_calls(
    proposed: list[dict],
    *,
    days: int,
    already: set[tuple[str, int, int]],
    budget: int,
) -> tuple[list[SearchJobsArgs], list[str]]:
    """Validate the model's tool calls. Returns accepted calls and notes about rejected ones."""
    accepted: list[SearchJobsArgs] = []
    notes: list[str] = []
    keys = set(already)
    for call in proposed:
        if call.get("name") != "search_jobs":
            notes.append(f"ignored unknown tool '{call.get('name')}'")
            continue
        raw_args = dict(call.get("args") or {})
        if raw_args.get("max_days_old") not in (None, days):
            notes.append(f"set max_days_old to the round's {days} days for '{raw_args.get('query')}'")
        raw_args["max_days_old"] = days  # the graph owns the date window
        try:
            args = SearchJobsArgs.model_validate(raw_args)
        except ValidationError as exc:
            notes.append(f"ignored invalid call {call.get('args')}: {exc.errors()[0]['msg']}")
            continue
        key = (args.query.lower().strip(), args.page, days)
        if key in keys:
            notes.append(f"skipped repeated call '{args.query}' page {args.page}")
            continue
        if len(accepted) >= budget:
            notes.append(f"dropped calls beyond the budget of {budget}")
            break
        keys.add(key)
        accepted.append(args)
    return accepted, notes


def fallback_calls(plan: SearchPlan, *, days: int, already: set[tuple[str, int, int]], budget: int) -> list[SearchJobsArgs]:
    """Deterministic plan when the model gives no usable calls: each untried title, page 1,
    then page 2 of the core title."""
    candidates = [(t, 1) for t in plan.title_variants] + [(plan.role, 2), (plan.role, 3)]
    calls: list[SearchJobsArgs] = []
    seen = set(already)
    for title, page in candidates:
        key = (title.lower().strip(), page, days)
        if key in seen:
            continue
        seen.add(key)
        calls.append(SearchJobsArgs(query=title, page=page, max_days_old=days))
        if len(calls) >= budget:
            break
    return calls


def count_in_scope(state: ScoutState) -> int:
    """Postings that count toward the sample. Once relevance verdicts exist (Phase 4) only
    relevant ones count; before that, every unique in-scope posting does."""
    postings = state.get("postings") or {}
    verdicts = state.get("relevance") or {}
    if not verdicts:
        return len(postings)
    return sum(1 for pid in postings if verdicts.get(pid) and verdicts[pid].relevant)


# ---------------------------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------------------------

class RetrievalNodes:
    def __init__(self, llm: StructuredLLM, settings: Settings, jobs_source):
        self.llm = llm
        self.settings = settings
        self.search_tool = make_search_jobs_tool(jobs_source)

    def _ask_model_for_calls(self, state: ScoutState, plan: SearchPlan, round_no: int, days: int, budget: int):
        attempts = state.get("search_attempts", [])
        prompt = FETCH_USER.format(
            role=plan.role,
            variants=", ".join(plan.title_variants),
            location=plan.city,
            round=round_no,
            max_round=plan.max_retries,
            round_kind="initial search" if round_no == 0 else "broadening retry",
            max_days_old=days,
            budget=budget,
            collected=count_in_scope(state),
            target=plan.target_postings,
            minimum=plan.min_relevant_postings,
            history=describe_history(attempts),
        )
        model = self.llm.chat_model("reasoning").bind_tools([self.search_tool])
        reply = model.invoke([SystemMessage(FETCH_SYSTEM), HumanMessage(prompt)])
        text = reply.content if isinstance(reply.content, str) else " ".join(
            part.get("text", "") for part in reply.content if isinstance(part, dict)
        )
        return list(reply.tool_calls or []), (text.strip() or None)

    def fetch_postings(self, state: ScoutState) -> dict:
        plan: SearchPlan = state["plan"]
        round_no = state.get("search_round", 0)
        days = days_for_round(plan, round_no)
        budget = self.settings.max_tool_calls_per_round
        already = made_calls(state.get("search_attempts", []))  # rounds are closed before the next fetch
        attempt = SearchAttempt(
            round=round_no,
            started_at=datetime.now(UTC),
            max_days_old=days,
            broadening=broadening_notes(plan, round_no),
        )
        errors: list[str] = []

        source = "llm"
        try:
            proposed, attempt.llm_rationale = self._ask_model_for_calls(state, plan, round_no, days, budget)
            calls, notes = select_calls(proposed, days=days, already=already, budget=budget)
            if notes:
                log.info("Tool-call validation: %s", "; ".join(notes))
        except Exception as exc:  # LLM outage, quota, malformed tool call
            log.warning("fetch: model could not plan tool calls (%s); using fallback", type(exc).__name__)
            errors.append(f"Round {round_no}: the model could not choose searches ({type(exc).__name__}); used the plan's titles")
            calls = []
        if not calls:
            calls = fallback_calls(plan, days=days, already=already, budget=budget)
            source = "fallback"

        raw_batch: list[dict] = []
        for args in calls:
            record = ToolCallRecord(query=args.query, page=args.page, max_days_old=days, source=source)
            try:
                # Plan exclusions are NOT sent to the API: Adzuna's what_exclude matches the whole
                # description, so "Manager" dropped any posting that mentions a manager. They are
                # applied to titles in the relevance step instead (processing/relevance.py).
                result = self.search_tool.invoke(
                    {**args.model_dump(), "where": plan.city, "country": plan.country_code, "exclude": None}
                )
                record.returned = len(result["results"])
                record.total_available = result["count"]
                record.provider = result.get("provider") or None
                record.cached = bool(result.get("cached"))
                raw_batch.extend(
                    {"query": args.query, "provider": record.provider or "adzuna", "record": r} for r in result["results"]
                )
            except JobsApiError as exc:
                record.error = f"{exc.kind}: {exc}"
                attempt.tool_calls.append(record)
                if exc.kind in ("auth", "budget"):
                    errors.append(f"Jobs API: {exc}")
                    break
                errors.append(f"Jobs API call '{args.query}' p{args.page} failed: {exc}")
                continue
            attempt.tool_calls.append(record)

        return {
            "raw_batch": raw_batch,
            "current_attempt": attempt,
            "status": RunStatus.RETRYING_SEARCH if round_no > 0 else RunStatus.RUNNING,
            "stage": "fetch_postings",
            "errors": errors,
        }

    def process_postings(self, state: ScoutState) -> dict:
        plan: SearchPlan = state["plan"]
        attempt: SearchAttempt = state["current_attempt"]
        existing = state.get("postings") or {}
        result = process_batch(
            state.get("raw_batch") or [],
            plan=plan,
            max_days_old=attempt.max_days_old,
            fetch_round=attempt.round,
            existing=existing,
        )
        attempt = attempt.model_copy(
            update={
                "raw_records": result.raw_records,
                "duplicates": result.duplicates,
                "excluded": result.excluded,
                "new_unique_postings": len(result.new_postings),
            }
        )
        # The round stays open (current_attempt) until assess_relevance records its relevant count.
        return {
            "postings": result.new_postings,
            "duplicates_removed": state.get("duplicates_removed", 0) + result.duplicates,
            "current_attempt": attempt,
            "raw_batch": [],
            "stage": "process_postings",
        }

    def broaden_search(self, state: ScoutState) -> dict:
        """Entered only from the sufficiency decision. Advances the round; the next fetch reads it."""
        return {"search_round": state.get("search_round", 0) + 1, "status": RunStatus.RETRYING_SEARCH, "stage": "broaden_search"}

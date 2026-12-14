"""Typed LangGraph state for the Talent Market Scout workflow.

Every field is documented because the assessment asks for a state schema we can explain
field by field. Reducers are chosen deliberately:

* ``operator.add`` for append-only logs (clarification rounds, search attempts, errors) and for
  results returned by parallel ``Send`` branches (skill batches), so concurrent writes combine.
* ``merge_by_key`` for postings and relevance verdicts keyed by ``posting_id``: a retry round can
  re-return the same posting without double counting it, which is our first dedupe guarantee.
* Plain fields (last write wins) for single-valued data such as the plan and analysis results.
"""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict

from app.schemas import (
    ClarificationExchange,
    CompensationAnalysis,
    DemandAnalysis,
    HiringRequest,
    MarketBrief,
    OutlookDecision,
    Posting,
    PostingSkillSet,
    RelevanceVerdict,
    RequestInterpretation,
    RunStatus,
    SearchAttempt,
    SearchPlan,
    SkillAnalysis,
)


def merge_by_key(left: dict | None, right: dict | None) -> dict:
    """Reducer: shallow-merge dicts keyed by posting_id. Later values replace earlier ones."""
    return {**(left or {}), **(right or {})}


class ScoutState(TypedDict, total=False):
    # ---- Intake & clarification -------------------------------------------------------------
    thread_id: str
    """Checkpointer thread for this run; copied into state so the brief can reference it."""

    request: HiringRequest
    """The user's original request. Never mutated, so we can always show what was asked."""

    interpretation: RequestInterpretation | None
    """Latest structured reading of request + all clarification answers. Re-computed each round."""

    clarifications: Annotated[list[ClarificationExchange], operator.add]
    """Every question round and its answers, in order. Feeds the brief's run notes."""

    clarification_round: int
    """How many clarification interrupts have happened; bounded by settings.max_clarification_rounds."""

    assumptions: Annotated[list[str], operator.add]
    """Anything the agent assumed rather than was told (e.g. 'Texas interpreted as Austin')."""

    # ---- Planning ---------------------------------------------------------------------------
    plan: SearchPlan | None
    """The approved (possibly user-edited) search plan. Retries update its date range/radius."""

    plan_review_note: str | None
    """What happened at the plan-approval interrupt: approved as-is, edited, or feedback given."""

    plan_decision: Literal["approved", "revise", "cancel", "invalid"] | None
    """Outcome of the plan-approval pause; read by the routing function after that node."""

    plan_feedback: str | None
    """User feedback from a rejected plan; consumed by the next plan draft."""

    plan_revisions: int
    """How many times the plan was re-drafted after rejection; bounded to avoid an endless loop."""

    # ---- Retrieval --------------------------------------------------------------------------
    search_round: int
    """0 for the initial fetch, 1..max_retries for broadened re-fetches."""

    search_attempts: Annotated[list[SearchAttempt], operator.add]
    """Per-round log: tool calls made, what was broadened, how many new postings arrived."""

    raw_batch: list[dict]
    """Raw API records from the latest fetch round ({query, record}); replaced each round."""

    current_attempt: SearchAttempt | None
    """The fetch round in progress: process_postings adds counts, assess_relevance adds the
    relevant count and appends it to search_attempts."""

    postings: Annotated[dict[str, Posting], merge_by_key]
    """All unique, normalized postings that passed city/date/quality filters, keyed by posting_id."""

    duplicates_removed: int
    """Running count of duplicate records dropped across all rounds (cross-posts, repeats)."""

    # ---- Relevance & extraction -------------------------------------------------------------
    relevance: Annotated[dict[str, RelevanceVerdict], merge_by_key]
    """Relevance verdict per posting_id, from deterministic rules or the LLM."""

    skill_results: Annotated[list[PostingSkillSet], operator.add]
    """Validated per-posting skills from parallel extraction batches (Send fan-out appends here)."""

    failed_skill_posting_ids: Annotated[list[str], operator.add]
    """Postings whose extraction failed after retries; excluded from skill stats and disclosed."""

    # ---- Analysis (all computed in Python) ---------------------------------------------------
    sample_sufficient: bool
    """True if relevant postings reached the plan's minimum; otherwise findings are downgraded."""

    demand: DemandAnalysis | None
    compensation: CompensationAnalysis | None
    skills: SkillAnalysis | None
    outlook: OutlookDecision | None

    # ---- Output ------------------------------------------------------------------------------
    brief: MarketBrief | None
    """Validated final brief (the JSON output)."""

    brief_markdown: str | None
    """Markdown rendered from ``brief``; never generated independently."""

    # ---- Run bookkeeping ---------------------------------------------------------------------
    status: RunStatus
    """Coarse status for the UI. Interrupt states are also derivable from the checkpoint."""

    stage: str
    """Name of the last node that completed, for progress display."""

    errors: Annotated[list[str], operator.add]
    """Non-fatal problems (API errors, failed batches), surfaced in run notes."""


class SkillBatchInput(TypedDict):
    """Private input for one parallel skill-extraction branch, dispatched with ``Send``."""

    batch_index: int
    role: str
    postings: list[Posting]

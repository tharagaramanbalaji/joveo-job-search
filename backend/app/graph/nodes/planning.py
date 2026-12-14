"""Search planning and the plan-approval pause (assignment Step 3 + recommended second pause)."""

from __future__ import annotations

import re

import logging
from typing import Any

from langgraph.types import interrupt
from pydantic import ValidationError

from app.config import Settings
from app.domain import currency_for_country
from app.graph.state import ScoutState
from app.llm.client import LLMError, StructuredLLM
from app.llm.prompts import PLAN_SYSTEM, PLAN_USER
from app.schemas import PlanDraft, PlanReview, RequestInterpretation, RunStatus, SearchPlan

log = logging.getLogger(__name__)

MAX_PLAN_REVISIONS = 3


def build_plan(
    interp: RequestInterpretation,
    draft: PlanDraft,
    settings: Settings,
    requested_currency: str | None,
) -> SearchPlan:
    """Combine the LLM's title expansion with config-driven search parameters."""
    role = interp.role or ""
    variants = [role] + [v for v in draft.title_variants if v.strip().lower() != role.lower()]
    scope = "city" if interp.location_city else "region"
    location = interp.location_city or interp.location_region or ""
    country = interp.country_code or settings.adzuna_country
    currency = requested_currency or currency_for_country(country, settings.default_currency)

    strategy = draft.strategy.strip() or (
        f"Search each title variant in {location}, newest first, then dedupe and filter for relevance."
    )
    return SearchPlan(
        role=role,
        title_variants=variants[:6],
        city=location,
        location_scope=scope,
        region=interp.location_region,
        country_code=country,
        max_days_old=settings.initial_days,
        target_postings=settings.target_postings,
        min_relevant_postings=settings.min_relevant_postings,
        max_retries=settings.max_search_retries,
        exclude_terms=draft.exclude_terms,
        currency=currency,
        assumptions=list(dict.fromkeys(interp.assumptions + draft.assumptions)),
        strategy=strategy
        + f" If fewer than {settings.min_relevant_postings} relevant postings are found, broaden up to "
        f"{settings.max_search_retries} times (more title variants, older postings, wider radius) "
        f"without leaving {location}.",
    )


def short_error(exc: Exception) -> str:
    """'model: ErrorType' pairs from an LLMError, without provider message bodies."""
    pairs = re.findall(r"([\w.-]+): (\w+Error)", str(exc))
    return "; ".join(f"{m}: {e}" for m, e in pairs) or type(exc).__name__


def parse_review(raw: Any) -> PlanReview:
    """Accept a PlanReview-shaped dict, or a bare bool for quick approve/reject."""
    if isinstance(raw, bool):
        return PlanReview(approved=raw)
    return PlanReview.model_validate(raw)


def describe_edits(before: SearchPlan, after: SearchPlan) -> list[str]:
    changes = []
    for field in SearchPlan.model_fields:
        old, new = getattr(before, field), getattr(after, field)
        if old != new:
            changes.append(f"{field}: {old!r} -> {new!r}")
    return changes


class PlanningNodes:
    def __init__(self, llm: StructuredLLM, settings: Settings):
        self.llm = llm
        self.settings = settings

    def plan(self, state: ScoutState) -> dict:
        interp = state["interpretation"]
        feedback = state.get("plan_feedback")
        update: dict = {"stage": "plan", "plan_feedback": None}
        try:
            draft = self.llm.structured(
                PlanDraft,
                PLAN_SYSTEM,
                PLAN_USER.format(
                    role=interp.role,
                    seniority=interp.seniority.value,
                    location=interp.location_city or interp.location_region,
                    scope="city" if interp.location_city else "whole region",
                    country=interp.country_code,
                    context=state["request"].additional_context or "none",
                    feedback=f"The user rejected the previous plan with this feedback: {feedback}" if feedback else "",
                ),
            )
        except LLMError as exc:
            log.warning("plan: LLM unavailable, using the role title only: %s", exc)
            draft = PlanDraft(title_variants=[interp.role or ""], strategy="")
            update["errors"] = [f"Title expansion unavailable; searching the requested title only ({short_error(exc)})"]

        update["plan"] = build_plan(interp, draft, self.settings, state["request"].currency)
        return update

    def approve_plan(self, state: ScoutState) -> dict:
        """Human-in-the-loop pause #2: nothing is fetched until the user approves the plan."""
        plan = state["plan"]
        raw = interrupt(
            {
                "type": "plan_approval",
                "plan": plan.model_dump(mode="json"),
                "revision": state.get("plan_revisions", 0),
            }
        )
        try:
            review = parse_review(raw)
        except ValidationError as exc:
            return {
                "plan_decision": "invalid",
                "stage": "approve_plan",
                "errors": [f"Plan review was not understood and the plan was shown again: {exc.errors()[0]['msg']}"],
            }

        if review.approved:
            if review.edited_plan is not None:
                edited = review.edited_plan
                if edited.max_retries > self.settings.max_search_retries:
                    edited = edited.model_copy(update={"max_retries": self.settings.max_search_retries})
                changes = describe_edits(plan, edited)
                return {
                    "plan": edited,
                    "plan_decision": "approved",
                    "plan_review_note": "Approved with edits: " + ("; ".join(changes) if changes else "none"),
                    "stage": "approve_plan",
                }
            return {"plan_decision": "approved", "plan_review_note": "Approved as proposed", "stage": "approve_plan"}

        revisions = state.get("plan_revisions", 0)
        if review.feedback and revisions < MAX_PLAN_REVISIONS:
            return {
                "plan_decision": "revise",
                "plan_feedback": review.feedback,
                "plan_revisions": revisions + 1,
                "plan_review_note": f"Rejected with feedback: {review.feedback}",
                "stage": "approve_plan",
            }
        return {
            "plan_decision": "cancel",
            "plan_review_note": "Rejected; research cancelled before any search",
            "status": RunStatus.CANCELLED,
            "stage": "approve_plan",
        }

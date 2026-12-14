"""Conditional-edge functions. Pure: they read state and return the next node's name.

Keeping routing here (not inside nodes) means every decision the graph makes is visible in one
file and testable without running an LLM.
"""

from __future__ import annotations

from typing import Literal

from app.graph.nodes.retrieval import count_in_scope
from app.graph.state import ScoutState
from app.schemas import RunStatus


def route_after_intake(state: ScoutState) -> Literal["interpret", "fail"]:
    return "fail" if state.get("status") == RunStatus.FAILED else "interpret"


def route_after_interpret(state: ScoutState) -> Literal["plan", "clarify", "fail"]:
    """Decision 1 of the assignment: is the request clear enough to research?"""
    if state.get("status") == RunStatus.FAILED:
        return "fail"
    interp = state["interpretation"]
    if interp.is_clear:
        return "plan"
    if interp.questions:
        return "clarify"
    # Unclear and nothing left to ask (question budget spent, no usable role/location).
    return "fail"


def route_after_plan_review(
    state: ScoutState,
) -> Literal["fetch_postings", "plan", "approve_plan", "cancel"]:
    decision = state.get("plan_decision")
    if decision == "approved":
        return "fetch_postings"
    if decision == "revise":
        return "plan"
    if decision == "invalid":
        return "approve_plan"
    return "cancel"


def route_after_sufficiency(state: ScoutState) -> Literal["analyse", "broaden_search", "no_data"]:
    """Decision 2 of the assignment: are there enough relevant postings?

    Enough -> analyse. Too few with retries left -> broaden and fetch again. Retries used up ->
    analyse what we have (the brief discloses the shortfall), or stop if there is nothing at all.
    """
    plan = state["plan"]
    found = count_in_scope(state)
    if found >= plan.min_relevant_postings:
        return "analyse"
    attempts = state.get("search_attempts") or []
    if found == 0 and attempts and any((c.error or "").startswith(("auth", "budget")) for c in attempts[-1].tool_calls):
        return "no_data"  # no usable credentials or quota: broadening cannot help
    if state.get("search_round", 0) < plan.max_retries:
        return "broaden_search"
    return "analyse" if found > 0 else "no_data"

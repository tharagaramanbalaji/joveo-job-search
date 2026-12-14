"""End-of-run nodes for early exits, and the Phase 3 retrieval placeholder."""

from __future__ import annotations

from app.graph.state import ScoutState
from app.schemas import RunStatus


def fail(state: ScoutState) -> dict:
    """Graceful stop when the request cannot be researched (empty, unclear after the question
    budget, or outside the data source's coverage). Reasons are already in ``errors``."""
    update: dict = {"status": RunStatus.FAILED, "stage": "fail"}
    interp = state.get("interpretation")
    if interp is not None and not interp.is_clear and not state.get("errors"):
        update["errors"] = [
            "The request is still too ambiguous to research after the clarification rounds: "
            + "; ".join(interp.ambiguity_reasons or ["role or location missing"])
        ]
    return update


def cancel(state: ScoutState) -> dict:
    return {"status": RunStatus.CANCELLED, "stage": "cancel"}


def no_data(state: ScoutState) -> dict:
    """Every search round returned zero usable postings: stop and explain, never fabricate."""
    plan = state.get("plan")
    where = f"{plan.role} in {plan.city}" if plan else "this request"
    rounds = len(state.get("search_attempts", []))
    found = len(state.get("postings") or {})
    detail = (
        f"{found} posting(s) were retrieved but none matched the role." if found
        else "The jobs API returned no usable postings."
    )
    return {
        "status": RunStatus.INSUFFICIENT_DATA,
        "stage": "no_data",
        "errors": [f"No relevant job postings were found for {where} after {rounds} search round(s). {detail}"],
    }


def analyse_placeholder(state: ScoutState) -> dict:
    """Replaced in Phases 4-6 by relevance, extraction, analysis and the brief."""
    return {"stage": "analyse", "status": RunStatus.COMPLETED}

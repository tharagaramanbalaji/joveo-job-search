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


def fetch_postings_placeholder(state: ScoutState) -> dict:
    """Replaced in Phase 3 by the LLM tool-calling fetch node. Kept so the graph runs end to end."""
    return {"stage": "fetch_postings", "status": RunStatus.COMPLETED}

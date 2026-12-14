"""Thin controller over the compiled graph: start, resume and inspect runs by thread ID.

Used by the API (Phase 7) and tests. It never simulates a pause: the pending question/plan is
read from the checkpoint's real ``interrupt()`` payload, and resuming sends ``Command(resume=...)``
on the same thread so the graph continues inside the paused node.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from langgraph.types import Command
from pydantic import BaseModel, Field

from app.schemas import HiringRequest, RunStatus

log = logging.getLogger(__name__)

_INTERRUPT_STATUS = {
    "clarification": RunStatus.AWAITING_CLARIFICATION,
    "plan_approval": RunStatus.AWAITING_PLAN_APPROVAL,
}
_TERMINAL = {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.INSUFFICIENT_DATA}


class RunNotFound(LookupError):
    pass


class NotAwaitingInput(RuntimeError):
    pass


class RunView(BaseModel):
    """What a client needs to render a run: status, the pending pause (if any), and progress."""

    thread_id: str
    status: RunStatus
    stage: str | None = None
    pending: dict[str, Any] | None = Field(None, description="The interrupt payload the user must answer")
    errors: list[str] = Field(default_factory=list)
    values: dict[str, Any] = Field(default_factory=dict, description="JSON-safe snapshot of key state fields")


class ScoutRunner:
    def __init__(self, graph, max_concurrency: int = 2):
        self.graph = graph
        self.max_concurrency = max_concurrency  # caps parallel Send branches (free-tier LLM quotas)

    def _config(self, thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}, "max_concurrency": self.max_concurrency}

    def start(self, request: HiringRequest, thread_id: str | None = None) -> RunView:
        thread_id = thread_id or str(uuid.uuid4())
        return self._run({"request": request, "thread_id": thread_id}, thread_id)

    def resume(self, thread_id: str, value: Any) -> RunView:
        current = self.view(thread_id)
        if current.pending is None:
            raise NotAwaitingInput(f"Run {thread_id} is not waiting for input (status: {current.status.value})")
        return self._run(Command(resume=value), thread_id)

    def _run(self, graph_input: Any, thread_id: str) -> RunView:
        try:
            self.graph.invoke(graph_input, self._config(thread_id))
        except Exception as exc:  # unexpected node error: checkpoint keeps the last good state
            log.exception("Run %s failed", thread_id)
            view = self.view(thread_id)
            view.status = RunStatus.FAILED
            view.errors.append(f"Unexpected error in the workflow: {type(exc).__name__}: {exc}")
            return view
        return self.view(thread_id)

    def view(self, thread_id: str) -> RunView:
        snapshot = self.graph.get_state(self._config(thread_id))
        if not snapshot.values:
            raise RunNotFound(thread_id)
        values = snapshot.values
        pending = None
        interrupts = getattr(snapshot, "interrupts", None) or [
            i for task in snapshot.tasks for i in getattr(task, "interrupts", ())
        ]
        if interrupts:
            pending = interrupts[0].value

        if pending is not None:
            status = _INTERRUPT_STATUS.get(pending.get("type"), RunStatus.RUNNING)
        elif not snapshot.next:
            stored = values.get("status")
            status = stored if stored in _TERMINAL else RunStatus.COMPLETED
        else:
            status = values.get("status", RunStatus.RUNNING)

        return RunView(
            thread_id=thread_id,
            status=status,
            stage=values.get("stage"),
            pending=pending,
            errors=list(values.get("errors", [])),
            values=_public_values(values),
        )


def _public_values(values: dict) -> dict:
    out: dict[str, Any] = {}
    for key in ("request", "interpretation", "plan", "demand", "compensation", "skills", "outlook", "brief"):
        if values.get(key) is not None:
            out[key] = values[key].model_dump(mode="json")
    out["clarifications"] = [c.model_dump(mode="json") for c in values.get("clarifications", [])]
    out["search_attempts"] = [a.model_dump(mode="json") for a in values.get("search_attempts", [])]
    out["postings_collected"] = len(values.get("postings") or {})
    verdicts = values.get("relevance") or {}
    out["relevant_postings"] = sum(1 for v in verdicts.values() if v.relevant)
    out["skills_extracted_for"] = len(values.get("skill_results") or [])
    out["skill_failures"] = len(values.get("failed_skill_posting_ids") or [])
    for key in ("plan_review_note", "clarification_round", "search_round", "duplicates_removed", "brief_markdown"):
        if key in values:
            out[key] = values[key]
    return out

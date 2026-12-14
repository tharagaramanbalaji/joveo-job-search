"""HTTP layer over ScoutRunner.

A live run takes minutes (LLM calls, API calls, parallel extraction), so the graph never runs
inside a request. ``RunManager`` starts and resumes runs on a worker thread and the client polls
``GET /api/runs/{id}``. Status always comes from the checkpoint (the same source the runner and
tests use); the manager only adds "busy" while a worker is advancing the run, and remembers a
crash that the checkpoint cannot record.
"""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from app.graph.runner import RunNotFound, RunView, ScoutRunner
from app.schemas import HiringRequest, PlanReview, RunStatus


class ClarificationAnswers(BaseModel):
    answers: dict[str, str] = Field(..., description="Question id -> the user's answer")


class RunManager:
    def __init__(self, runner: ScoutRunner, executor: Executor | None = None):
        self.runner = runner
        self.executor = executor or ThreadPoolExecutor(max_workers=2, thread_name_prefix="scout-run")
        self._lock = threading.Lock()
        self._busy: dict[str, Future] = {}
        self._crashed: dict[str, list[str]] = {}
        self._known: set[str] = set()

    # ----- commands -----

    def start(self, request: HiringRequest) -> RunView:
        thread_id = str(uuid.uuid4())
        with self._lock:
            self._known.add(thread_id)
        self._submit(thread_id, lambda: self.runner.start(request, thread_id=thread_id))
        return self.view(thread_id)

    def resume(self, thread_id: str, pause_type: str, value: Any) -> RunView:
        current = self.view(thread_id)
        if current.pending is None or current.pending.get("type") != pause_type:
            waiting = current.pending.get("type") if current.pending else None
            raise HTTPException(409, f"Run is not waiting for {pause_type} (status: {current.status.value}, waiting for: {waiting})")
        self._submit(thread_id, lambda: self.runner.resume(thread_id, value))
        return self.view(thread_id)

    def _submit(self, thread_id: str, work) -> None:
        def task():
            result = work()
            if result.status == RunStatus.FAILED:  # an unexpected node error is not in the checkpoint
                with self._lock:
                    self._crashed[thread_id] = list(result.errors)
            return result

        with self._lock:
            if thread_id in self._busy and not self._busy[thread_id].done():
                raise HTTPException(409, "Run is already working")
            self._crashed.pop(thread_id, None)
            claim: Future = Future()  # marks the run busy before the work starts
            self._busy[thread_id] = claim
        # Submit outside the lock: the task takes the lock itself if the run crashes.
        try:
            future = self.executor.submit(task)
        except BaseException:
            claim.set_result(None)
            raise
        with self._lock:
            self._busy[thread_id] = future

    # ----- queries -----

    def is_busy(self, thread_id: str) -> bool:
        with self._lock:
            future = self._busy.get(thread_id)
        return future is not None and not future.done()

    def view(self, thread_id: str) -> RunView:
        busy = self.is_busy(thread_id)
        try:
            view = self.runner.view(thread_id)
        except RunNotFound:
            with self._lock:
                known = thread_id in self._known
            if not known:
                raise HTTPException(404, "Run not found") from None
            # Started but the first checkpoint is not written yet.
            view = RunView(thread_id=thread_id, status=RunStatus.RUNNING, stage="intake")
        if busy:
            # The checkpoint may still show the pause that was just answered.
            view.pending = None
            view.status = RunStatus.RUNNING
        else:
            with self._lock:
                crashed = self._crashed.get(thread_id)
            if crashed:
                view.status = RunStatus.FAILED
                view.errors = list(dict.fromkeys(view.errors + crashed))
        return view


# ----- routes -----

router = APIRouter(prefix="/api/runs", tags=["runs"])


def manager(request: Request) -> RunManager:
    mgr = getattr(request.app.state, "run_manager", None)
    if mgr is None:
        factory = getattr(request.app.state, "run_manager_factory", None)
        if factory is None:
            raise HTTPException(503, "The agent is not configured")
        try:
            mgr = factory()
        except Exception as exc:  # missing keys etc.: say so instead of a bare 500
            raise HTTPException(503, f"The agent could not start: {exc}") from exc
        request.app.state.run_manager = mgr
    return mgr


class RunResponse(RunView):
    busy: bool = False


def _respond(mgr: RunManager, view: RunView) -> RunResponse:
    return RunResponse(**view.model_dump(), busy=mgr.is_busy(view.thread_id))


@router.post("", status_code=202, response_model=RunResponse)
def start_run(body: HiringRequest, request: Request) -> RunResponse:
    if not body.has_any_input():
        raise HTTPException(422, "Give a role, a location or a free-text request")
    mgr = manager(request)
    return _respond(mgr, mgr.start(body))


@router.get("/{thread_id}", response_model=RunResponse)
def get_run(thread_id: str, request: Request) -> RunResponse:
    mgr = manager(request)
    return _respond(mgr, mgr.view(thread_id))


@router.post("/{thread_id}/clarification", status_code=202, response_model=RunResponse)
def answer_clarification(thread_id: str, body: ClarificationAnswers, request: Request) -> RunResponse:
    mgr = manager(request)
    return _respond(mgr, mgr.resume(thread_id, "clarification", {"answers": body.answers}))


@router.post("/{thread_id}/plan", status_code=202, response_model=RunResponse)
def review_plan(thread_id: str, body: PlanReview, request: Request) -> RunResponse:
    mgr = manager(request)
    return _respond(mgr, mgr.resume(thread_id, "plan_approval", body.model_dump(mode="json", exclude_none=True)))


def _brief(mgr: RunManager, thread_id: str) -> RunView:
    view = mgr.view(thread_id)
    if not view.values.get("brief"):
        raise HTTPException(409, f"No brief yet (status: {view.status.value})")
    return view


@router.get("/{thread_id}/brief.md", response_class=PlainTextResponse)
def brief_markdown(thread_id: str, request: Request) -> PlainTextResponse:
    view = _brief(manager(request), thread_id)
    return PlainTextResponse(
        view.values.get("brief_markdown") or "",
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="market-brief-{thread_id[:8]}.md"'},
    )


@router.get("/{thread_id}/brief.json")
def brief_json(thread_id: str, request: Request):
    view = _brief(manager(request), thread_id)
    return JSONResponse(
        view.values["brief"],
        headers={"Content-Disposition": f'attachment; filename="market-brief-{thread_id[:8]}.json"'},
    )

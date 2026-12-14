"""Phase 7: HTTP run routes over the real compiled graph (scripted LLM, mocked Adzuna)."""

from __future__ import annotations

import threading
from concurrent.futures import Executor, Future, ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.api.runs import RunManager
from app.graph.runner import RunView
from app.main import app
from app.schemas import RunStatus
from tests.test_workflow_hitl import CLEAR_DA, DA_DRAFT, ENGINEER_RESOLVED, ENGINEER_TEXAS, SE_DRAFT, make_runner


class InlineExecutor(Executor):
    """Runs work immediately so each request returns after the graph has advanced."""

    def submit(self, fn, *args, **kwargs):
        future: Future = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except BaseException as exc:  # noqa: BLE001 - mirror a real executor
            future.set_exception(exc)
        return future


@pytest.fixture
def client_for(settings):
    def build(script, executor=None):
        runner, llm = make_runner(script, settings)
        app.state.run_manager = RunManager(runner, executor or InlineExecutor())
        return TestClient(app), llm

    yield build
    app.state.run_manager = None


def test_clear_request_runs_to_brief_through_plan_approval(client_for):
    client, _ = client_for({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]})

    r = client.post("/api/runs", json={"role": "Data Analyst", "location": "Bangalore"})
    assert r.status_code == 202
    run = r.json()
    assert run["status"] == "awaiting_plan_approval" and run["busy"] is False
    assert run["pending"]["plan"]["city"] == "Bangalore"

    r = client.post(f"/api/runs/{run['thread_id']}/plan", json={"approved": True})
    assert r.status_code == 202
    done = client.get(f"/api/runs/{run['thread_id']}").json()
    assert done["status"] == "completed" and done["pending"] is None
    assert done["values"]["brief"]["hiring_outlook"]["label"]

    md = client.get(f"/api/runs/{run['thread_id']}/brief.md")
    assert md.status_code == 200 and md.text.startswith("# Talent market brief: Data Analyst")
    assert "attachment" in md.headers["content-disposition"]
    js = client.get(f"/api/runs/{run['thread_id']}/brief.json").json()
    assert js == done["values"]["brief"]


def test_ambiguous_request_answers_clarification_then_plan(client_for):
    client, _ = client_for({"RequestInterpretation": [ENGINEER_TEXAS, ENGINEER_RESOLVED], "PlanDraft": [SE_DRAFT]})

    run = client.post("/api/runs", json={"raw_text": "Find engineers in Texas"}).json()
    assert run["status"] == "awaiting_clarification"
    assert {q["id"] for q in run["pending"]["questions"]} == {"discipline", "city"}

    r = client.post(f"/api/runs/{run['thread_id']}/clarification",
                    json={"answers": {"discipline": "Software", "city": "Austin"}})
    assert r.status_code == 202
    view = client.get(f"/api/runs/{run['thread_id']}").json()
    assert view["status"] == "awaiting_plan_approval"
    assert view["pending"]["plan"]["city"] == "Austin"


def test_answering_the_wrong_pause_is_a_conflict(client_for):
    client, _ = client_for({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]})
    run = client.post("/api/runs", json={"role": "Data Analyst", "location": "Bangalore"}).json()

    r = client.post(f"/api/runs/{run['thread_id']}/clarification", json={"answers": {"x": "y"}})
    assert r.status_code == 409
    assert client.get(f"/api/runs/{run['thread_id']}/brief.md").status_code == 409


def test_rejecting_the_plan_cancels_without_searching(client_for):
    client, _ = client_for({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]})
    run = client.post("/api/runs", json={"role": "Data Analyst", "location": "Bangalore"}).json()

    client.post(f"/api/runs/{run['thread_id']}/plan", json={"approved": False})
    view = client.get(f"/api/runs/{run['thread_id']}").json()
    assert view["status"] == "cancelled"
    assert view["values"]["postings_collected"] == 0


def test_unknown_run_and_empty_request(client_for):
    client, _ = client_for({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]})
    assert client.get("/api/runs/nope").status_code == 404
    assert client.post("/api/runs", json={}).status_code == 422


def test_busy_run_hides_the_answered_pause(settings):
    """While a worker advances the run, the old interrupt must not be offered again."""
    runner, _ = make_runner({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]}, settings)
    gate = threading.Event()
    original = runner.resume

    def slow_resume(*a, **kw):
        gate.wait(5)
        return original(*a, **kw)

    runner.resume = slow_resume
    pool = ThreadPoolExecutor(max_workers=1)
    mgr = RunManager(runner, pool)
    tid = runner.start(__import__("app.schemas", fromlist=["HiringRequest"]).HiringRequest(
        role="Data Analyst", location="Bangalore")).thread_id
    mgr._known.add(tid)

    mgr.resume(tid, "plan_approval", {"approved": True})
    view = mgr.view(tid)
    assert mgr.is_busy(tid) and view.status == RunStatus.RUNNING and view.pending is None

    gate.set()
    pool.shutdown(wait=True)
    assert mgr.view(tid).status == RunStatus.COMPLETED


def test_crash_in_worker_is_reported_as_failed(settings):
    runner, _ = make_runner({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]}, settings)
    mgr = RunManager(runner, InlineExecutor())
    tid = mgr.start(__import__("app.schemas", fromlist=["HiringRequest"]).HiringRequest(
        role="Data Analyst", location="Bangalore")).thread_id

    runner.resume = lambda *a, **kw: RunView(thread_id=tid, status=RunStatus.FAILED, errors=["boom"])
    mgr.resume(tid, "plan_approval", {"approved": True})
    view = mgr.view(tid)
    assert view.status == RunStatus.FAILED and "boom" in view.errors

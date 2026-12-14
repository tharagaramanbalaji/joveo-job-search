"""Phase 2: clarification and plan-approval pauses, resume on the same thread, routing, fallbacks.

These run the real compiled graph with a real checkpointer and real ``interrupt()``; only the LLM
is scripted.
"""

from __future__ import annotations

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.config import Settings
from app.graph.builder import build_graph
from app.graph.nodes.clarification import apply_guards, normalize_answers
from app.graph.routing import route_after_interpret, route_after_plan_review
from app.graph.runner import NotAwaitingInput, RunNotFound, ScoutRunner
from app.llm.client import LLMError, invoke_with_retries
from app.schemas import (
    ClarificationQuestion,
    HiringRequest,
    PlanDraft,
    RequestInterpretation,
    RunStatus,
)
from tests.conftest import FakeLLMWithTools, MockAdzuna, adzuna_record

# ---------- scripted LLM outputs ----------

CLEAR_DA = RequestInterpretation(
    role="Data Analyst", location_city="Bangalore", location_region="Karnataka",
    country_code="in", seniority="mid", is_clear=True,
    assumptions=["Country India inferred from Bangalore"],
)
DA_DRAFT = PlanDraft(
    title_variants=["Data Analyst", "Business Analyst - Data", "BI Analyst"],
    exclude_terms=["data entry"],
    strategy="Search the core title and close variants in Bangalore.",
)
ENGINEER_TEXAS = RequestInterpretation(
    role=None, location_city=None, location_region="Texas", country_code="us", is_clear=False,
    ambiguity_reasons=["'Engineer' spans software, civil, mechanical", "Texas is a state"],
    questions=[
        ClarificationQuestion(id="discipline", field="role", question="Which kind of engineer?",
                              options=["Software", "Civil", "Mechanical"]),
        ClarificationQuestion(id="city", field="location", question="Which city in Texas?",
                              options=["Austin", "Houston", "Dallas", "All of Texas"]),
    ],
)
ENGINEER_RESOLVED = RequestInterpretation(
    role="Software Engineer", location_city="Austin", location_region="Texas",
    country_code="us", is_clear=True,
)
SE_DRAFT = PlanDraft(title_variants=["Software Engineer", "Software Developer"], strategy="Core titles in Austin.")


def make_runner(script, settings, checkpointer=None):
    """Phase 2 tests focus on the pauses; retrieval gets a healthy mock API with 40 postings."""
    settings = Settings(_env_file=None, adzuna_app_id="test-id", adzuna_app_key="test-key")
    llm = FakeLLMWithTools(script, tool_turns=[[{"args": {"query": "Data Analyst"}}]])
    api = MockAdzuna(default=[adzuna_record(i, company=f"Employer {i}") for i in range(40)])
    graph = build_graph(llm, settings, checkpointer or InMemorySaver(), jobs_source=api.client(settings))
    return ScoutRunner(graph), llm


# ---------- clear request: goes straight to plan approval ----------

def test_clear_request_skips_clarification_and_pauses_for_plan(settings):
    runner, llm = make_runner({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]}, settings)
    view = runner.start(HiringRequest(role="Data Analyst", location="Bangalore"))

    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL
    assert view.pending["type"] == "plan_approval"
    plan = view.pending["plan"]
    assert plan["city"] == "Bangalore" and plan["country_code"] == "in" and plan["currency"] == "INR"
    assert plan["title_variants"][0] == "Data Analyst"
    assert (plan["max_days_old"], plan["target_postings"], plan["min_relevant_postings"], plan["max_retries"]) == (30, 50, 30, 2)
    assert view.values["clarifications"] == []
    assert llm.counts["RequestInterpretation"] == 1


def test_approving_plan_resumes_same_thread_to_completion(settings):
    runner, llm = make_runner({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]}, settings)
    tid = runner.start(HiringRequest(role="Data Analyst", location="Bangalore")).thread_id

    done = runner.resume(tid, {"approved": True})

    assert done.thread_id == tid
    assert done.status == RunStatus.COMPLETED
    assert done.stage == "write_brief"
    assert done.values["postings_collected"] == 40
    assert done.values["plan_review_note"] == "Approved as proposed"
    # Resuming did not restart the graph: interpretation and planning ran once each.
    assert (llm.counts["RequestInterpretation"], llm.counts["PlanDraft"]) == (1, 1)


# ---------- ambiguous request: Engineer, Texas ----------

def test_ambiguous_request_pauses_then_resumes_with_answers_in_state(settings):
    seen_prompts = []

    def resolved(user_prompt):
        seen_prompts.append(user_prompt)
        return ENGINEER_RESOLVED

    runner, llm = make_runner(
        {"RequestInterpretation": [ENGINEER_TEXAS, resolved], "PlanDraft": [SE_DRAFT]}, settings
    )
    view = runner.start(HiringRequest(raw_text="Find engineers in Texas"))

    assert view.status == RunStatus.AWAITING_CLARIFICATION
    assert view.pending["round"] == 1
    assert 1 <= len(view.pending["questions"]) <= 3
    assert {q["id"] for q in view.pending["questions"]} == {"discipline", "city"}

    view = runner.resume(view.thread_id, {"discipline": "Software", "city": "Austin"})

    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL
    assert view.pending["plan"]["city"] == "Austin"
    assert view.pending["plan"]["currency"] == "USD"
    # Answers were stored in state and given to the re-interpretation.
    exchange = view.values["clarifications"][0]
    assert exchange["answers"] == {"discipline": "Software", "city": "Austin"}
    assert "A: Software" in seen_prompts[0] and "A: Austin" in seen_prompts[0]
    assert llm.counts["RequestInterpretation"] == 2


def test_region_only_answer_is_accepted_after_user_chooses_it(settings):
    whole_state = RequestInterpretation(
        role="Civil Engineer", location_region="Texas", country_code="us", is_clear=True,
    )
    runner, _ = make_runner(
        {"RequestInterpretation": [ENGINEER_TEXAS, whole_state], "PlanDraft": [SE_DRAFT]}, settings
    )
    tid = runner.start(HiringRequest(role="Engineer", location="Texas")).thread_id
    view = runner.resume(tid, {"discipline": "Civil", "city": "All of Texas"})

    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL
    assert view.pending["plan"]["city"] == "Texas"
    assert view.pending["plan"]["location_scope"] == "region"


def test_vague_answers_are_bounded_then_fail_gracefully_without_role(settings):
    # The model keeps finding the request unclear and the user keeps answering vaguely.
    runner, llm = make_runner({"RequestInterpretation": [ENGINEER_TEXAS]}, settings)
    tid = runner.start(HiringRequest(raw_text="engineers in texas")).thread_id

    view = runner.resume(tid, {"discipline": "any", "city": "not sure"})
    assert view.status == RunStatus.AWAITING_CLARIFICATION and view.pending["round"] == 2

    view = runner.resume(tid, "whatever")
    assert view.status == RunStatus.FAILED
    assert view.pending is None
    assert any("ambiguous" in e for e in view.errors)
    assert llm.counts["RequestInterpretation"] == 3  # initial + one per round, never more


def test_vague_answers_with_usable_request_proceed_with_assumption(settings):
    usable_but_unsure = RequestInterpretation(
        role="Software Engineer", location_region="Texas", country_code="us", is_clear=False,
        questions=[ClarificationQuestion(id="city", field="location", question="Which city?")],
    )
    runner, _ = make_runner(
        {"RequestInterpretation": [usable_but_unsure], "PlanDraft": [SE_DRAFT]}, settings
    )
    tid = runner.start(HiringRequest(role="Software Engineer", location="Texas")).thread_id
    runner.resume(tid, "dunno")
    view = runner.resume(tid, "anywhere")

    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL
    assumptions = view.pending["plan"]["assumptions"]
    assert any("Proceeded after 2 clarification round(s)" in a for a in assumptions)


def test_missing_location_is_never_invented(settings):
    # Even if the model claims the request is clear, a missing location forces a question.
    overconfident = RequestInterpretation(role="Data Analyst", is_clear=True)
    runner, _ = make_runner({"RequestInterpretation": [overconfident]}, settings)
    view = runner.start(HiringRequest(role="Data Analyst"))

    assert view.status == RunStatus.AWAITING_CLARIFICATION
    assert [q["id"] for q in view.pending["questions"]] == ["location"]


def test_empty_request_fails_without_calling_llm(settings):
    runner, llm = make_runner({}, settings)
    view = runner.start(HiringRequest())
    assert view.status == RunStatus.FAILED
    assert llm.calls == []


def test_unsupported_country_fails_gracefully(settings):
    tokyo = RequestInterpretation(role="Data Analyst", location_city="Tokyo", country_code="jp", is_clear=True)
    runner, _ = make_runner({"RequestInterpretation": [tokyo]}, settings)
    view = runner.start(HiringRequest(role="Data Analyst", location="Tokyo"))
    assert view.status == RunStatus.FAILED
    assert any("not covered" in e for e in view.errors)


# ---------- LLM failure / malformed output ----------

def test_interpret_llm_outage_falls_back_to_asking_user(settings):
    runner, _ = make_runner({"RequestInterpretation": [LLMError("overloaded")]}, settings)
    view = runner.start(HiringRequest(role="Data Analyst", location="Bangalore"))
    assert view.status == RunStatus.AWAITING_CLARIFICATION
    assert any("fell back" in e for e in view.errors)


def test_plan_llm_failure_uses_role_title_only(settings):
    runner, _ = make_runner({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [LLMError("bad json")]}, settings)
    view = runner.start(HiringRequest(role="Data Analyst", location="Bangalore"))
    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL
    assert view.pending["plan"]["title_variants"] == ["Data Analyst"]


def test_invoke_with_retries_feeds_error_back_then_succeeds():
    prompts = []

    def attempt(prompt):
        prompts.append(prompt)
        if len(prompts) == 1:
            return RequestInterpretation.model_validate({"is_clear": "not-a-bool"})
        return CLEAR_DA

    assert invoke_with_retries(attempt, "base", max_attempts=2, label="t") == CLEAR_DA
    assert "rejected" in prompts[1] and prompts[1].startswith("base")


def test_invoke_with_retries_raises_llm_error_when_exhausted():
    with pytest.raises(LLMError):
        invoke_with_retries(lambda p: None, "x", max_attempts=2, label="t")


# ---------- plan review: edit, revise, cancel, invalid ----------

def _paused_at_plan(settings, drafts=(DA_DRAFT,)):
    runner, llm = make_runner({"RequestInterpretation": [CLEAR_DA], "PlanDraft": list(drafts)}, settings)
    view = runner.start(HiringRequest(role="Data Analyst", location="Bangalore"))
    return runner, llm, view


def test_user_edits_plan_and_edits_are_kept_and_recorded(settings):
    runner, _, view = _paused_at_plan(settings)
    edited = {**view.pending["plan"], "max_days_old": 14, "title_variants": ["Data Analyst", "SQL Analyst"]}

    done = runner.resume(view.thread_id, {"approved": True, "edited_plan": edited})

    assert done.status == RunStatus.COMPLETED
    assert done.values["plan"]["max_days_old"] == 14
    assert done.values["plan"]["title_variants"] == ["Data Analyst", "SQL Analyst"]
    assert "max_days_old: 30 -> 14" in done.values["plan_review_note"]


def test_rejection_with_feedback_redrafts_and_pauses_again(settings):
    seen = []
    revised = PlanDraft(title_variants=["Data Analyst", "Product Analyst"], strategy="Revised.")
    runner, llm, view = _paused_at_plan(settings, drafts=(DA_DRAFT, lambda u: seen.append(u) or revised))

    view = runner.resume(view.thread_id, {"approved": False, "feedback": "Drop BI roles, add product analysts"})

    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL
    assert view.pending["revision"] == 1
    assert "Product Analyst" in view.pending["plan"]["title_variants"]
    assert "Drop BI roles" in seen[0]
    assert llm.counts["PlanDraft"] == 2


def test_rejection_without_feedback_cancels_before_any_search(settings):
    runner, _, view = _paused_at_plan(settings)
    done = runner.resume(view.thread_id, False)
    assert done.status == RunStatus.CANCELLED
    assert done.stage == "cancel"


def test_invalid_review_payload_reshows_plan(settings):
    runner, _, view = _paused_at_plan(settings)
    view = runner.resume(view.thread_id, {"approved": "maybe?"})
    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL
    assert any("not understood" in e for e in view.errors)


def test_edited_plan_cannot_exceed_retry_cap(settings):
    runner, _, view = _paused_at_plan(settings)
    bad = {**view.pending["plan"], "max_retries": 5}
    view = runner.resume(view.thread_id, {"approved": True, "edited_plan": bad})
    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL  # schema rejects >2, plan shown again


# ---------- checkpoint / thread semantics ----------

def test_resume_works_from_a_freshly_built_graph_on_the_same_checkpointer(settings):
    """Simulates a new API request handler: only the thread ID and checkpointer are shared."""
    saver = InMemorySaver()
    script = {"RequestInterpretation": [ENGINEER_TEXAS, ENGINEER_RESOLVED], "PlanDraft": [SE_DRAFT]}
    first, _ = make_runner(script, settings, saver)
    tid = first.start(HiringRequest(raw_text="Engineer, Texas")).thread_id

    second, llm2 = make_runner({"RequestInterpretation": [ENGINEER_RESOLVED], "PlanDraft": [SE_DRAFT]}, settings, saver)
    view = second.resume(tid, {"discipline": "Software", "city": "Austin"})

    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL
    assert view.values["request"]["raw_text"] == "Engineer, Texas"
    assert llm2.counts["RequestInterpretation"] == 1  # only the post-answer interpretation


def test_threads_are_isolated(settings):
    runner, _ = make_runner({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]}, settings)
    a = runner.start(HiringRequest(role="Data Analyst", location="Bangalore"))
    b = runner.start(HiringRequest(role="Data Analyst", location="Bangalore"))
    runner.resume(a.thread_id, True)
    assert runner.view(a.thread_id).status == RunStatus.COMPLETED
    assert runner.view(b.thread_id).status == RunStatus.AWAITING_PLAN_APPROVAL


def test_resume_when_not_paused_is_rejected(settings):
    runner, _ = make_runner({"RequestInterpretation": [CLEAR_DA], "PlanDraft": [DA_DRAFT]}, settings)
    tid = runner.start(HiringRequest(role="Data Analyst", location="Bangalore")).thread_id
    runner.resume(tid, True)
    with pytest.raises(NotAwaitingInput):
        runner.resume(tid, True)


def test_unknown_thread_raises(settings):
    runner, _ = make_runner({}, settings)
    with pytest.raises(RunNotFound):
        runner.view("nope")


# ---------- pure helpers ----------

def test_routing_functions():
    clear = {"interpretation": CLEAR_DA}
    assert route_after_interpret(clear) == "plan"
    assert route_after_interpret({"interpretation": ENGINEER_TEXAS}) == "clarify"
    assert route_after_interpret({"interpretation": CLEAR_DA, "status": RunStatus.FAILED}) == "fail"
    assert route_after_plan_review({"plan_decision": "approved"}) == "fetch_postings"
    assert route_after_plan_review({"plan_decision": "revise"}) == "plan"
    assert route_after_plan_review({"plan_decision": "invalid"}) == "approve_plan"
    assert route_after_plan_review({"plan_decision": "cancel"}) == "cancel"


def test_guards_cap_questions_at_three_and_dedupe_ids():
    qs = [ClarificationQuestion(id="q", field=f"f{i}", question="?") for i in range(3)]
    interp = RequestInterpretation(is_clear=False, questions=qs)
    out = apply_guards(interp, HiringRequest(raw_text="x"), rounds_done=0, max_rounds=2)
    assert len(out.questions) == 3
    assert len({q.id for q in out.questions}) == 3


def test_region_only_requires_a_round_before_accepting():
    interp = RequestInterpretation(role="Nurse", location_region="Texas", country_code="us", is_clear=True)
    assert not apply_guards(interp, HiringRequest(raw_text="x"), 0, 2).is_clear
    assert apply_guards(interp, HiringRequest(raw_text="x"), 1, 2).is_clear


def test_normalize_answers_accepts_several_shapes():
    qs = [ClarificationQuestion(id="a", field="role", question="?"),
          ClarificationQuestion(id="b", field="location", question="?")]
    assert normalize_answers({"answers": {"a": "x", "zzz": "y"}}, qs) == {"a": "x"}
    assert normalize_answers("Austin", qs) == {"a": "Austin"}
    assert normalize_answers(42, qs) == {}
    assert normalize_answers({"a": "  ", "b": "Austin"}, qs) == {"b": "Austin"}

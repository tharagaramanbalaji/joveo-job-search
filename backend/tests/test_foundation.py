"""Phase 1 foundation tests: config, redaction, schemas, typed state."""

from __future__ import annotations

import logging

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from app.config import Settings
from app.graph.state import ScoutState, merge_by_key
from app.logging_setup import RedactingFilter, redact
from app.schemas import (
    ClarificationQuestion,
    HiringOutlook,
    HiringRequest,
    Insight,
    OutlookLabel,
    Posting,
    RequestInterpretation,
    SearchPlan,
)


# ---------- config ----------

def make_settings(**kw) -> Settings:
    # _env_file=None isolates tests from a developer's real .env
    return Settings(_env_file=None, **kw)


def test_defaults_match_handoff():
    s = make_settings()
    assert (s.target_postings, s.min_relevant_postings, s.initial_days, s.max_search_retries) == (50, 30, 30, 2)
    assert s.default_currency == "INR"


def test_min_cannot_exceed_target():
    with pytest.raises(ValidationError):
        make_settings(target_postings=20, min_relevant_postings=30)


def test_retries_capped_at_two_per_assignment():
    with pytest.raises(ValidationError):
        make_settings(max_search_retries=3)


def test_missing_credentials_reports_names_not_values():
    s = make_settings(google_api_key="AIzaRealKeyValue", adzuna_app_id="change-me")
    missing = s.missing_credentials()
    assert missing == ["ADZUNA_APP_ID", "ADZUNA_APP_KEY", "JOOBLE_API_KEY"]
    assert "AIzaRealKeyValue" not in repr(s)


def test_missing_credentials_follow_the_selected_provider():
    assert make_settings().missing_credentials()[0] == "GOOGLE_API_KEY"
    assert make_settings(llm_provider="anthropic").missing_credentials()[0] == "ANTHROPIC_API_KEY"


def test_gemini_api_key_env_alias(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaFromAlias")
    assert make_settings().google_api_key.get_secret_value() == "AIzaFromAlias"


def test_default_models_are_gemini():
    s = make_settings()
    assert s.llm_provider == "google"
    assert s.reasoning_model.startswith("gemini") and s.extraction_model.startswith("gemini")


# ---------- redaction ----------

def test_redacts_adzuna_credentials_in_urls():
    url = "https://api.adzuna.com/v1/api/jobs/in/search/1?app_id=abc123&app_key=SECRET&what=data"
    assert redact(url) == "https://api.adzuna.com/v1/api/jobs/in/search/1?app_id=***&app_key=***&what=data"


def test_redacts_google_key():
    assert "SECRETPART" not in redact("url?key=AIzaSyA1234567890SECRETPART_abc")


def test_redacts_anthropic_key():
    assert "SECRET" not in redact("key sk-ant-api03-SECRET used")


def test_filter_scrubs_formatted_log_args():
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "GET %s", ("/x?app_key=SECRET",), None)
    RedactingFilter().filter(record)
    assert "SECRET" not in record.getMessage()


# ---------- schemas ----------

def test_hiring_request_blank_strings_become_none():
    r = HiringRequest(role="  ", location="Bangalore", currency="inr")
    assert r.role is None and r.currency == "INR" and r.has_any_input()


def test_interpretation_limits_questions_to_three():
    q = ClarificationQuestion(id="q", field="role", question="Which?")
    with pytest.raises(ValidationError):
        RequestInterpretation(is_clear=False, questions=[q, q, q, q])


def test_outlook_label_must_be_one_of_three():
    HiringOutlook(label="Hard to fill", reason="x", confidence="Low")
    with pytest.raises(ValidationError):
        HiringOutlook(label="Easy", reason="x", confidence="Low")
    assert {o.value for o in OutlookLabel} == {"Favourable", "Competitive", "Hard to fill"}


def test_outlook_reason_collapsed_to_one_line():
    o = HiringOutlook(label="Competitive", reason="many employers\n  chasing", confidence="Medium")
    assert o.reason == "many employers chasing"


def test_insight_requires_non_negative_support():
    with pytest.raises(ValidationError):
        Insight(dimension="demand", finding="x", confidence="High", supporting_postings=-1)


def test_plan_dedupes_title_variants_case_insensitively():
    p = SearchPlan(role="Data Analyst", city="Bangalore", title_variants=["BI Analyst", "bi analyst", " ", "Data Analyst"])
    assert p.title_variants == ["BI Analyst", "Data Analyst"]


def test_plan_rejects_more_than_two_retries():
    with pytest.raises(ValidationError):
        SearchPlan(role="x", city="y", max_retries=3)


# ---------- state ----------

def _posting(pid: str, title: str = "Data Analyst") -> Posting:
    return Posting(posting_id=pid, source_id=pid, title=title, normalized_title=title.lower())


def test_merge_by_key_does_not_double_count():
    merged = merge_by_key({"a": 1, "b": 2}, {"b": 3, "c": 4})
    assert merged == {"a": 1, "b": 3, "c": 4}
    assert merge_by_key(None, None) == {}


def test_state_reducers_in_a_compiled_graph_with_checkpointer():
    """Two nodes both write postings/errors; reducers must merge, and the checkpoint must hold it."""

    def first(state: ScoutState) -> dict:
        return {"postings": {"p1": _posting("p1"), "p2": _posting("p2")}, "errors": ["e1"], "stage": "first"}

    def second(state: ScoutState) -> dict:
        # p2 re-returned (as on a retry round) must not create a duplicate.
        return {"postings": {"p2": _posting("p2"), "p3": _posting("p3")}, "errors": ["e2"], "stage": "second"}

    g = StateGraph(ScoutState)
    g.add_node("first", first)
    g.add_node("second", second)
    g.add_edge(START, "first")
    g.add_edge("first", "second")
    g.add_edge("second", END)
    app = g.compile(checkpointer=InMemorySaver())

    cfg = {"configurable": {"thread_id": "t-1"}}
    out = app.invoke({"request": HiringRequest(role="Data Analyst", location="Bangalore")}, cfg)

    assert sorted(out["postings"]) == ["p1", "p2", "p3"]
    assert out["errors"] == ["e1", "e2"]
    assert out["stage"] == "second"
    # The checkpointer persisted typed Pydantic objects on the thread.
    saved = app.get_state(cfg).values
    assert isinstance(saved["postings"]["p1"], Posting)
    assert isinstance(saved["request"], HiringRequest)


def test_build_chat_model_uses_gemini_without_network():
    from app.llm.client import build_chat_model

    model = build_chat_model(make_settings(google_api_key="AIzaTestKey"), "gemini-flash-latest")
    assert type(model).__name__ == "ChatGoogleGenerativeAI"
    assert model.temperature == 0


def test_build_chat_model_without_key_raises_llm_error():
    from app.llm.client import LLMError, build_chat_model

    with pytest.raises(LLMError):
        build_chat_model(make_settings(), "gemini-flash-latest")

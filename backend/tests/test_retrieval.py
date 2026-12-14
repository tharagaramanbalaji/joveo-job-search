"""Phase 3: Adzuna client, search_jobs tool, processing, LLM-directed fetch and the retry loop.

The HTTP layer is a ``httpx.MockTransport`` (real client code, fake network) and the records are
SYNTHETIC, shaped like Adzuna's documented response. No real API is called here.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.graph.builder import build_graph
from app.graph.nodes.retrieval import days_for_round, fallback_calls, select_calls
from app.graph.routing import route_after_sufficiency
from app.graph.runner import ScoutRunner
from app.llm.client import LLMError
from app.processing.locations import matches_location
from app.processing.postings import normalize_record, process_batch
from app.processing.text import normalize_company, normalize_title
from app.schemas import (
    HiringRequest,
    PlanDraft,
    RequestInterpretation,
    RunStatus,
    SearchAttempt,
    SearchPlan,
    ToolCallRecord,
)
from app.tools.adzuna import AdzunaError
from app.tools.sources import make_search_jobs_tool
from tests.conftest import FakeLLMWithTools, MockAdzuna, adzuna_record

PLAN = SearchPlan(role="Data Analyst", title_variants=["Data Analyst", "BI Analyst", "SQL Analyst"], city="Bangalore", country_code="in")


def batch(records, query="Data Analyst"):
    return [{"query": query, "record": r} for r in records]


# =============================================================================================
# Adzuna client
# =============================================================================================

def test_client_sends_expected_params_and_parses(adzuna_settings):
    api = MockAdzuna(default=[adzuna_record(1)], total=812)
    page = api.client(adzuna_settings).search(
        country="in", what="data analyst", where="Bangalore", page=2, max_days_old=30, what_exclude=["intern"]
    )
    req = api.requests[0]
    assert req.url.path.endswith("/jobs/in/search/2")
    params = dict(req.url.params)
    assert params["title_only"] == "data analyst" and "what" not in params and params["where"] == "Bangalore"
    assert params["max_days_old"] == "30" and params["sort_by"] == "date"
    assert params["what_exclude"] == "intern" and params["results_per_page"] == "50"
    assert page.count == 812


def test_client_retries_rate_limit_then_succeeds(adzuna_settings):
    api = MockAdzuna(default=[adzuna_record(1)], errors={("x", 1): [429, 429]})
    page = api.client(adzuna_settings).search(country="in", what="x", where="Bangalore")
    assert len(page.results) == 1 and len(api.requests) == 3


@pytest.mark.parametrize("failures,kind", [([500, 502, 503], "server"), (["timeout"] * 3, "timeout"), ([429] * 3, "rate_limit")])
def test_client_gives_up_after_max_attempts(adzuna_settings, failures, kind):
    api = MockAdzuna(errors={("x", 1): failures})
    with pytest.raises(AdzunaError) as err:
        api.client(adzuna_settings).search(country="in", what="x", where="Bangalore")
    assert err.value.kind == kind and len(api.requests) == 3


def test_client_does_not_retry_auth_errors_and_hides_keys(adzuna_settings):
    api = MockAdzuna(errors={("x", 1): [401]})
    with pytest.raises(AdzunaError) as err:
        api.client(adzuna_settings).search(country="in", what="x", where="Bangalore")
    assert err.value.kind == "auth" and len(api.requests) == 1
    assert "test-key" not in str(err.value) and "test-id" not in str(err.value)


def test_client_without_credentials_never_calls_api(settings):
    api = MockAdzuna()
    with pytest.raises(AdzunaError) as err:
        api.client(settings).search(country="in", what="x", where="Bangalore")
    assert err.value.kind == "auth" and api.requests == []


def test_client_rejects_non_json(adzuna_settings):
    import httpx

    from app.tools.adzuna import AdzunaClient

    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>oops</html>")))
    with pytest.raises(AdzunaError) as err:
        AdzunaClient(adzuna_settings, http=http, backoff_base=0).search(country="in", what="x", where="y")
    assert err.value.kind == "server"


def test_tool_schema_hides_location_from_the_model(adzuna_settings):
    tool = make_search_jobs_tool(MockAdzuna().client(adzuna_settings))
    visible = set(tool.tool_call_schema.model_json_schema()["properties"])
    assert visible == {"query", "page", "max_days_old"}


# =============================================================================================
# Processing
# =============================================================================================

def test_normalize_record_keeps_raw_and_stable_id():
    raw = adzuna_record(7, title="Sr. Data Analyst (SQL)", salary=(600000, 900000), predicted=True)
    p = normalize_record(raw, query="data analyst", fetch_round=1, country="in")
    assert p.posting_id == "adz_1007" and p.source_id == "1007"
    assert p.raw == raw and p.url.endswith("/1007")
    assert "<strong>" not in p.description
    assert p.normalized_title == "sr data analyst"
    assert p.salary.is_predicted and p.salary.raw_min == 600000 and p.salary.currency == "INR"
    assert p.fetch_round == 1 and p.found_by_query == "data analyst"


def test_unusable_records_are_excluded_and_counted():
    bad = [{"id": "", "title": "x"}, {"id": "9", "title": "   "}, adzuna_record(1)]
    r = process_batch(batch(bad), plan=PLAN, max_days_old=30, fetch_round=0, existing={})
    assert len(r.new_postings) == 1 and r.excluded == {"missing id or title": 2}


def test_city_constraint_and_aliases():
    recs = [
        adzuna_record(1, city="Bengaluru"),             # alias: kept
        adzuna_record(2, city="Mumbai", region="Maharashtra"),  # other city: dropped
        adzuna_record(3, city="Hosur", region="Tamil Nadu"),    # nearby town: dropped (no broadening)
    ]
    r = process_batch(batch(recs), plan=PLAN, max_days_old=30, fetch_round=0, existing={})
    assert list(r.new_postings) == ["adz_1001"]
    assert r.excluded == {"outside Bangalore": 2}


def test_matches_location_is_word_based():
    assert matches_location("Delhi", "New Delhi, Delhi", None)
    assert not matches_location("Pune", "Punela Road, Goa", ["India", "Goa"])
    assert matches_location("Texas", "Austin, Travis County", ["US", "Texas", "Travis County", "Austin"])


def test_date_constraint_uses_round_window():
    recs = [adzuna_record(1, days_ago=5, company="A"), adzuna_record(2, days_ago=45, company="B")]
    r30 = process_batch(batch(recs), plan=PLAN, max_days_old=30, fetch_round=0, existing={})
    r60 = process_batch(batch(recs), plan=PLAN, max_days_old=60, fetch_round=1, existing={})
    assert len(r30.new_postings) == 1 and r30.excluded == {"older than 30 days": 1}
    assert len(r60.new_postings) == 2


def test_dedupe_same_id_across_rounds_and_cross_posts():
    first = process_batch(batch([adzuna_record(1)]), plan=PLAN, max_days_old=30, fetch_round=0, existing={})
    again = [
        adzuna_record(1),                                                   # same Adzuna id
        {**adzuna_record(2), "company": {"display_name": "ACME Analytics Private Limited"}},  # cross-post
        adzuna_record(3, company="Other Corp"),                             # genuinely different
    ]
    second = process_batch(batch(again), plan=PLAN, max_days_old=30, fetch_round=1, existing=first.new_postings)
    assert second.duplicates == 2
    assert list(second.new_postings) == ["adz_1003"]


def test_postings_without_company_dedupe_on_description():
    a = {**adzuna_record(1), "company": {}}
    b = {**adzuna_record(2), "company": {}}  # different description text (posting number)
    r = process_batch(batch([a, b]), plan=PLAN, max_days_old=30, fetch_round=0, existing={})
    assert len(r.new_postings) == 2


def test_processing_handles_more_than_200_postings():
    # 260 records from 100 employers x 3 titles; 40 are exact cross-posts of earlier records.
    recs = [adzuna_record(i, company=f"Employer {i % 100}", title=f"Data Analyst {(i // 100) % 3}") for i in range(220)]
    recs += [{**adzuna_record(1000 + i, company=f"Employer {i}", title="Data Analyst 0")} for i in range(40)]
    r = process_batch(batch(recs), plan=PLAN, max_days_old=30, fetch_round=0, existing={})
    assert r.raw_records == 260
    assert len(r.new_postings) == 220 and r.duplicates == 40


def test_text_normalizers():
    assert normalize_title("Data Analyst – Bangalore (Hybrid)") == "data analyst bangalore"
    assert normalize_company("Infosys Technologies Pvt. Ltd.") == "infosys technologies"
    assert normalize_company("Acme Inc") == normalize_company("ACME, Inc.")
    assert normalize_company(None) is None


# =============================================================================================
# Tool-call selection (pure)
# =============================================================================================

def test_select_calls_validates_clamps_dedupes_and_caps():
    proposed = [
        {"name": "search_jobs", "args": {"query": "Data Analyst", "max_days_old": 365, "where": "Mumbai"}},
        {"name": "search_jobs", "args": {"query": "data analyst"}},            # repeat (case-insensitive)
        {"name": "search_jobs", "args": {"query": "BI Analyst", "page": 99}},   # invalid page
        {"name": "web_search", "args": {"query": "x"}},                         # unknown tool
        {"name": "search_jobs", "args": {"query": "SQL Analyst"}},
        {"name": "search_jobs", "args": {"query": "Reporting Analyst"}},
    ]
    calls, notes = select_calls(proposed, days=30, already=set(), budget=2)
    assert [c.query for c in calls] == ["Data Analyst", "SQL Analyst"]
    assert all(c.max_days_old == 30 for c in calls)
    assert any("budget" in n for n in notes) and any("unknown tool" in n for n in notes)


def test_fallback_covers_every_title_before_page_two():
    plan = PLAN.model_copy(update={"title_variants": [f"T{i}" for i in range(6)]})
    calls = fallback_calls(plan, days=30, already={("t0", 1, 30)}, budget=6)
    assert [(c.query, c.page) for c in calls] == [("T1", 1), ("T2", 1), ("T3", 1), ("T4", 1), ("T5", 1), ("Data Analyst", 2)]


def test_days_double_each_round_capped_at_90():
    assert [days_for_round(PLAN, r) for r in (0, 1, 2)] == [30, 60, 90]
    assert days_for_round(PLAN.model_copy(update={"max_days_old": 60}), 2) == 90


def test_sufficiency_routing():
    def state(n, rnd, err=None):
        postings = {f"p{i}": object() for i in range(n)}
        attempt = SearchAttempt(round=rnd, started_at=datetime.now(UTC), max_days_old=30,
                                tool_calls=[ToolCallRecord(query="q", page=1, max_days_old=30, error=err)])
        return {"plan": PLAN, "postings": postings, "search_round": rnd, "search_attempts": [attempt]}

    assert route_after_sufficiency(state(30, 0)) == "analyse"
    assert route_after_sufficiency(state(10, 0)) == "broaden_search"
    assert route_after_sufficiency(state(10, 2)) == "analyse"   # retries used: continue with what we have
    assert route_after_sufficiency(state(0, 2)) == "no_data"
    assert route_after_sufficiency(state(0, 0, err="auth: bad key")) == "no_data"


# =============================================================================================
# End-to-end retrieval through the graph (scripted LLM, mock API)
# =============================================================================================

CLEAR = RequestInterpretation(role="Data Analyst", location_city="Bangalore", country_code="in", is_clear=True)
DRAFT = PlanDraft(title_variants=["Data Analyst", "BI Analyst", "SQL Analyst"], strategy="Core titles.")


def run_to_end(settings, api, tool_turns, approve=True):
    llm = FakeLLMWithTools({"RequestInterpretation": [CLEAR], "PlanDraft": [DRAFT]}, tool_turns=tool_turns)
    runner = ScoutRunner(build_graph(llm, settings, InMemorySaver(), jobs_source=api.client(settings)))
    view = runner.start(HiringRequest(role="Data Analyst", location="Bangalore"))
    assert view.status == RunStatus.AWAITING_PLAN_APPROVAL
    return runner.resume(view.thread_id, approve), llm


def test_model_chosen_calls_run_with_injected_location(adzuna_settings):
    api = MockAdzuna(default=[adzuna_record(i, company=f"E{i}") for i in range(35)])
    turns = [[{"args": {"query": "Data Analyst", "where": "Mumbai"}}, {"args": {"query": "BI Analyst"}}]]
    view, llm = run_to_end(adzuna_settings, api, turns)

    assert view.status == RunStatus.COMPLETED
    assert llm.tool_chat.bound == ["search_jobs"]
    assert {r.url.params["where"] for r in api.requests} == {"Bangalore"}
    assert [r.url.params["title_only"] for r in api.requests] == ["Data Analyst", "BI Analyst"]
    attempt = view.values["search_attempts"][0]
    assert attempt["tool_calls"][0]["source"] == "llm" and attempt["llm_rationale"]
    # Both queries return the same 35 records: the second set is all duplicates.
    assert view.values["postings_collected"] == 35 and view.values["duplicates_removed"] == 35


def test_plan_exclusions_are_not_sent_to_the_api(adzuna_settings):
    """Live Bangalore run: what_exclude=Senior Manager ... matched whole descriptions and cut
    Adzuna's results from ~60 to 5. Exclusions apply to titles in the relevance step only."""
    draft = PlanDraft(title_variants=["Data Analyst"], exclude_terms=["Senior", "Manager"], strategy="Core title.")
    api = MockAdzuna(default=[adzuna_record(i, company=f"E{i}") for i in range(35)]
                     + [adzuna_record(99, title="Senior Data Analyst", company="Big Co")])
    llm = FakeLLMWithTools({"RequestInterpretation": [CLEAR], "PlanDraft": [draft]},
                           tool_turns=[[{"args": {"query": "Data Analyst"}}]])
    runner = ScoutRunner(build_graph(llm, adzuna_settings, InMemorySaver(), jobs_source=api.client(adzuna_settings)))
    view = runner.resume(runner.start(HiringRequest(role="Data Analyst", location="Bangalore")).thread_id, True)

    assert view.status == RunStatus.COMPLETED
    assert all("what_exclude" not in r.url.params for r in api.requests)
    assert view.values["postings_collected"] == 36 and view.values["relevant_postings"] == 35


def test_too_few_postings_broadens_at_most_twice_then_continues(adzuna_settings):
    api = MockAdzuna(default=[adzuna_record(i, company=f"E{i}") for i in range(8)])
    turns = [
        [{"args": {"query": "Data Analyst"}}],
        [{"args": {"query": "Data Analyst"}}, {"args": {"query": "Reporting Analyst"}}],  # repeat of round 0 is allowed: new date window
        [{"args": {"query": "Data Analyst"}}],
    ]
    view, llm = run_to_end(adzuna_settings, api, turns)

    attempts = view.values["search_attempts"]
    assert [a["round"] for a in attempts] == [0, 1, 2]
    assert [a["max_days_old"] for a in attempts] == [30, 60, 90]
    assert "Date range extended from 30 to 60 days" in attempts[1]["broadening"]
    assert {r.url.params["where"] for r in api.requests} == {"Bangalore"}   # never broadened location
    assert view.status == RunStatus.COMPLETED and view.stage == "write_brief"
    assert view.values["postings_collected"] == 8
    assert "round 0" in llm.tool_chat.prompts[1]  # the model saw the history of earlier calls


def test_enough_postings_first_round_means_no_retry(adzuna_settings):
    api = MockAdzuna(default=[adzuna_record(i, company=f"E{i}") for i in range(40)])
    view, _ = run_to_end(adzuna_settings, api, [[{"args": {"query": "Data Analyst"}}]])
    assert len(view.values["search_attempts"]) == 1


def test_zero_results_ends_as_insufficient_data(adzuna_settings):
    view, _ = run_to_end(adzuna_settings, MockAdzuna(default=[]), [[{"args": {"query": "Data Analyst"}}]])
    assert view.status == RunStatus.INSUFFICIENT_DATA
    assert len(view.values["search_attempts"]) == 3
    assert any("No relevant job postings" in e and "no usable postings" in e for e in view.errors)


def test_bad_credentials_stop_without_retries(adzuna_settings):
    api = MockAdzuna(errors={("data analyst", 1): [401] * 5, ("bi analyst", 1): [401] * 5})
    turns = [[{"args": {"query": "Data Analyst"}}, {"args": {"query": "BI Analyst"}}]]
    view, _ = run_to_end(adzuna_settings, api, turns)
    assert view.status == RunStatus.INSUFFICIENT_DATA
    assert len(view.values["search_attempts"]) == 1
    assert len(api.requests) == 1  # stopped the round at the first auth failure


def test_one_failing_call_does_not_lose_the_others(adzuna_settings):
    api = MockAdzuna(
        pages={("bi analyst", 1): [adzuna_record(i, company=f"E{i}") for i in range(31)]},
        errors={("data analyst", 1): [429, 429, 429]},
    )
    turns = [[{"args": {"query": "Data Analyst"}}, {"args": {"query": "BI Analyst"}}]]
    view, _ = run_to_end(adzuna_settings, api, turns)
    calls = view.values["search_attempts"][0]["tool_calls"]
    assert calls[0]["error"].startswith("rate_limit") and calls[1]["returned"] == 31
    assert view.status == RunStatus.COMPLETED
    assert any("failed" in e for e in view.errors)


def test_model_failure_falls_back_to_plan_titles(adzuna_settings):
    api = MockAdzuna(default=[adzuna_record(i, company=f"E{i}") for i in range(40)])
    view, _ = run_to_end(adzuna_settings, api, [LLMError("quota exceeded")])
    attempt = view.values["search_attempts"][0]
    assert {c["source"] for c in attempt["tool_calls"]} == {"fallback"}
    assert [c["query"] for c in attempt["tool_calls"]][:3] == ["Data Analyst", "BI Analyst", "SQL Analyst"]
    assert any("could not choose searches" in e for e in view.errors)


def test_model_returning_no_tool_calls_falls_back(adzuna_settings):
    api = MockAdzuna(default=[adzuna_record(i, company=f"E{i}") for i in range(40)])
    view, _ = run_to_end(adzuna_settings, api, [[]])
    assert view.values["search_attempts"][0]["tool_calls"][0]["source"] == "fallback"

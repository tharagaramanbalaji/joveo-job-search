"""Phase 6: facts, narrative validation, brief assembly and the Markdown renderer."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.analysis.market import analyse_compensation, analyse_demand, analyse_skills, normalize_salaries
from app.analysis.outlook import classify_outlook
from app.graph.builder import build_graph
from app.graph.nodes.brief import BriefNodes
from app.graph.runner import ScoutRunner
from app.processing.text import normalize_title
from app.report.brief import text_problem, validate_narrative
from app.report.facts import allowed_numbers, build_facts, money, numbers_in, ungrounded_numbers
from app.report.markdown import render_markdown
from app.schemas import (
    BriefNarrative,
    HiringRequest,
    MarketBrief,
    NarrativeInsight,
    OutlookLabel,
    PlanDraft,
    Posting,
    PostingSkillSet,
    RelevanceVerdict,
    RequestInterpretation,
    SalaryInfo,
    SearchAttempt,
    SearchPlan,
    SkillMention,
    ToolCallRecord,
)
from tests.conftest import FakeLLM, FakeLLMWithTools, MockAdzuna, adzuna_record

NOW = datetime.now(UTC)
PLAN = SearchPlan(role="Data Analyst", title_variants=["Data Analyst"], city="Bangalore", country_code="in", currency="INR",
                  min_relevant_postings=5, assumptions=["Country inferred as India from Bangalore"])


def make_state(n=8, salaries=((1_100_000, 1_500_000), (1_900_000, 2_000_000), (1_200_000, 2_000_000))):
    postings = {}
    for i in range(n):
        sal = salaries[i] if i < len(salaries) else None
        postings[f"adz_{i}"] = Posting(
            posting_id=f"adz_{i}", source_id=str(i), title="Data Analyst", normalized_title=normalize_title("Data Analyst"),
            company=f"Employer {i % 4}", normalized_company=f"employer {i % 4}", url=f"https://example.test/{i}",
            created_at=NOW - timedelta(days=i), salary=SalaryInfo(raw_min=sal[0], raw_max=sal[1], currency="INR") if sal else SalaryInfo(),
        )
    attempts = [SearchAttempt(round=0, started_at=NOW, max_days_old=30, tool_calls=[
        ToolCallRecord(query="Data Analyst", page=1, max_days_old=30, provider="adzuna", returned=n, total_available=61)],
        new_unique_postings=n, relevant_after_round=n)]
    sets = [PostingSkillSet(posting_id=f"adz_{i}", skills=[SkillMention(canonical="SQL", phrase="sql", kind="technical", known=True)])
            for i in range(n)]
    relevant = list(postings.values())
    normalized = normalize_salaries(relevant, "INR")
    demand = analyse_demand(normalized, plan=PLAN, attempts=attempts, duplicates_removed=1,
                            skill_sets={s.posting_id: s for s in sets}, sample_sufficient=True)
    comp = analyse_compensation(normalized, currency="INR", sample_sufficient=True)
    skills = analyse_skills(normalized, sets, [], sample_sufficient=True)
    return {
        "thread_id": "t-1", "request": HiringRequest(role="Data Analyst", location="Bangalore"), "plan": PLAN,
        "postings": {p.posting_id: p for p in normalized},
        "relevance": {pid: RelevanceVerdict(posting_id=pid, relevant=True, confidence="High", reason="title") for pid in postings},
        "search_attempts": attempts, "search_round": 0, "sample_sufficient": True, "clarifications": [],
        "assumptions": [], "errors": [], "demand": demand, "compensation": comp, "skills": skills,
        "outlook": classify_outlook(demand, comp, skills, True),
    }


def facts_for(state):
    postings = list(state["postings"].values())
    return build_facts(PLAN, postings, len(postings), state["demand"], state["compensation"], state["skills"], state["outlook"])


# ---- facts and number grounding -------------------------------------------------------------

def test_money_and_number_normalization():
    assert money(1_525_000, "INR") == "₹15.25 lakh" and money(1_200_000, "INR") == "₹12 lakh"
    assert money(116_000, "USD") == "$116,000"
    assert numbers_in("₹15.0 lakh, 1,525,000 and 27%") == {"15", "1525000", "27"}


def test_ungrounded_numbers_allows_small_counts_only():
    allowed = {"61", "33"}
    assert ungrounded_numbers("61 postings, top 5 employers", allowed) == set()
    assert ungrounded_numbers("about 70 postings", allowed) == {"70"}


def test_facts_carry_python_confidence_and_valid_evidence():
    state = make_state()
    facts = facts_for(state)
    ids = {f.id for f in facts}
    assert {"demand_volume", "demand_employers", "pay_disclosed", "skills_top", "outlook"} <= ids
    for f in facts:
        assert set(f.evidence) <= set(state["postings"])
    pay = next(f for f in facts if f.id == "pay_disclosed")
    assert pay.confidence == state["compensation"].confidence.level
    assert "3 of 8" in pay.text and pay.supporting_postings == 3


def test_salary_fact_with_no_disclosures_says_so():
    state = make_state(salaries=())
    pay = next(f for f in facts_for(state) if f.id == "pay_disclosed")
    assert "no pay figure" in pay.text


# ---- narrative validation -------------------------------------------------------------------

@pytest.mark.parametrize("text,problem", [
    ("Demand is strong with 61 postings.", None),
    ("Demand is strong with 75 postings.", "numbers not in the facts: 75"),
    ("There is a talent shortage for analysts.", "candidate supply"),
    ("The market is Hard to fill.", "different outlook label"),
    ("", "empty"),
])
def test_text_problem(text, problem):
    found = text_problem(text, {"61"}, OutlookLabel.COMPETITIVE)
    assert (found is None) if problem is None else (problem in found)


def test_validate_keeps_good_fields_and_rejects_bad_ones():
    state = make_state()
    facts = facts_for(state)
    allowed = allowed_numbers(facts, [])
    label = state["outlook"].label
    narrative = BriefNarrative(
        summary="Demand looks steady across 8 relevant postings.",
        insights=[NarrativeInsight(fact_id="demand_volume", finding="The API listed 61 matching postings."),
                  NarrativeInsight(fact_id="pay_disclosed", finding="Pay is around ₹40 lakh."),        # invented
                  NarrativeInsight(fact_id="made_up", finding="Something.")],                          # unknown id
        outlook_reason="Many employers are hiring.",
        recommendation_notes=["Lead with SQL.", "Offer ₹99 lakh."],
    )
    accepted, problems = validate_narrative(narrative, facts, allowed, label)
    assert accepted["summary"].startswith("Demand looks steady")
    assert set(accepted["findings"]) == {"demand_volume"}
    assert accepted["notes"] == ["Lead with SQL."]
    assert len(problems) == 3


# ---- node: retry, fallback and assembly -----------------------------------------------------

def good_narrative(prompt: str) -> BriefNarrative:
    fact_ids = re.findall(r"^(\w+) \|", prompt, flags=re.M)
    return BriefNarrative(summary="Eight relevant postings were found.",
                          insights=[NarrativeInsight(fact_id=f, finding=f"Restated {f}.") for f in fact_ids],
                          outlook_reason="Several employers compete for the same profile.",
                          recommendation_notes=["Lead the advert with SQL."])


def test_brief_retries_once_after_rejection_then_uses_llm_text():
    bad = BriefNarrative(summary="Pay is ₹77 lakh.", insights=[], outlook_reason="x 123", recommendation_notes=[])
    llm = FakeLLM({"BriefNarrative": [bad, good_narrative]})
    out = BriefNodes(llm, None).write_brief(make_state())
    brief: MarketBrief = out["brief"]
    assert brief.narrative_source == "llm"
    assert brief.summary == "Eight relevant postings were found."
    assert all(i.finding.startswith("Restated") for i in brief.insights)
    assert len(llm.calls) == 2 and "rejected" in llm.calls[1][1]


def test_brief_falls_back_to_templates_without_llm():
    brief = BriefNodes(FakeLLM(), None).write_brief(make_state())["brief"]
    assert brief.narrative_source == "template"
    assert "8 relevant Data Analyst postings" in brief.summary
    assert brief.hiring_outlook.reason.startswith(brief.hiring_outlook.label.value)


def test_brief_numbers_come_from_python_not_llm():
    state = make_state()
    brief = BriefNodes(FakeLLM({"BriefNarrative": [good_narrative]}), None).write_brief(state)["brief"]
    assert brief.hiring_outlook.label == state["outlook"].label
    for insight in brief.insights:
        assert insight.confidence in {"High", "Medium", "Low"}
    band = brief.recommendations.salary_band
    assert (band.low, band.high) == (1_300_000, 1_950_000)  # min..max mid-points: only 3 disclosed (< 5)
    assert "only 3" in band.basis and brief.recommendations.lead_skills == ["SQL"]
    assert {e.posting_id for e in brief.evidence} <= set(state["postings"])
    assert any("indicative" in n for n in brief.recommendations.notes)


def test_markdown_is_rendered_from_the_same_brief():
    out = BriefNodes(FakeLLM({"BriefNarrative": [good_narrative]}), None).write_brief(make_state())
    brief, md = out["brief"], out["brief_markdown"]
    for heading in ("## Summary", "## Insights", "## Recommendations", "## Hiring outlook", "## Run notes"):
        assert heading in md
    assert brief.summary in md and f"**{brief.hiring_outlook.label.value}**" in md
    for insight in brief.insights:
        assert insight.finding in md
    assert MarketBrief.model_validate_json(brief.model_dump_json()) == brief  # JSON round-trips


def test_insufficient_sample_is_disclosed():
    state = make_state(n=3)
    state["sample_sufficient"] = False
    brief = BriefNodes(FakeLLM(), None).write_brief(state)["brief"]
    assert any("below the minimum" in x for x in brief.run_notes.limitations)


# ---- end to end through the graph -----------------------------------------------------------

def test_graph_writes_brief(adzuna_settings):
    records = [adzuna_record(i, company=f"Employer {i}", salary=(1_000_000, 1_400_000) if i < 6 else None) for i in range(35)]
    skills = lambda prompt: __import__("app.schemas", fromlist=["SkillBatchResult"]).SkillBatchResult(
        postings=[{"posting_id": pid, "skills": [{"phrase": "SQL"}]} for pid in re.findall(r"posting_id: (\S+)", prompt)])
    llm = FakeLLMWithTools({"RequestInterpretation": [RequestInterpretation(role="Data Analyst", location_city="Bangalore", country_code="in", is_clear=True)],
                            "PlanDraft": [PlanDraft(title_variants=["Data Analyst"], strategy="x")],
                            "SkillBatchResult": [skills], "BriefNarrative": [good_narrative]},
                           tool_turns=[[{"args": {"query": "Data Analyst"}}]])
    runner = ScoutRunner(build_graph(llm, adzuna_settings, InMemorySaver(), jobs_source=MockAdzuna(default=records, total=35).client(adzuna_settings)))
    view = runner.resume(runner.start(HiringRequest(role="Data Analyst", location="Bangalore")).thread_id, True)
    assert view.status == "completed" and view.stage == "write_brief"
    brief = MarketBrief.model_validate(view.values["brief"])
    assert brief.run_notes.postings_analysed == 35 and brief.narrative_source == "llm"
    assert "Adzuna" in brief.data_source
    assert view.values["brief_markdown"].startswith("# Talent market brief: Data Analyst, Bangalore")


# ---- regressions found on the live brief ----------------------------------------------------

def test_posting_urls_drop_tracking_query():
    from app.processing.postings import normalize_record
    record = adzuna_record(1)
    record["redirect_url"] = "https://www.adzuna.in/details/1?utm_medium=api&utm_source=APPID"
    posting = normalize_record(record, query="x", fetch_round=0, country="in")
    assert posting.url == "https://www.adzuna.in/details/1"
    assert "APPID" not in posting.model_dump_json()


def test_skill_case_variants_and_bi_merge():
    from app.analysis.market import analyse_skills
    from app.processing.skills import canonical_skill
    assert canonical_skill("BI")[0] == canonical_skill("business intelligence")[0] == "Business Intelligence"
    postings = [Posting(posting_id=f"p{i}", source_id=str(i), title="t", normalized_title="t") for i in range(2)]
    sets = [PostingSkillSet(posting_id="p0", skills=[SkillMention(canonical="Looker Studio", phrase="Looker Studio", kind="tool", known=False)]),
            PostingSkillSet(posting_id="p1", skills=[SkillMention(canonical="looker studio", phrase="looker studio", kind="tool", known=False)])]
    stats = analyse_skills(postings, sets, [], sample_sufficient=True)
    assert [(s.skill, s.postings) for s in stats.top_skills] == [("Looker Studio", 2)]


def test_few_salaries_are_shown_as_a_range_not_quartiles():
    state = make_state()
    pay = next(f for f in facts_for(state) if f.id == "pay_disclosed")
    assert "range from" in pay.text and "middle half" not in pay.text

"""Phase 5: salary normalization and statistics, demand, skills, confidence and the outlook rules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.analysis.confidence import demand_confidence, salary_confidence, skills_confidence
from app.analysis.market import (
    analyse_compensation,
    analyse_demand,
    analyse_skills,
    api_reported_total,
    api_total_window,
    normalize_salaries,
    seniority_from_title,
)
from app.analysis.outlook import classify_outlook, label_for, recency_signal, volume_signal
from app.analysis.salary import normalize_salary, parse_salary_text, salary_stats
from app.graph.builder import build_graph
from app.graph.runner import ScoutRunner
from app.processing.text import normalize_title
from app.schemas import (
    CompensationAnalysis,
    Confidence,
    ConfidenceAssessment,
    DemandAnalysis,
    HiringRequest,
    OutlookLabel,
    PlanDraft,
    Posting,
    PostingSkillSet,
    RequestInterpretation,
    SalaryInfo,
    SalaryPeriod,
    SalaryStats,
    SearchAttempt,
    SearchPlan,
    SkillAnalysis,
    SkillMention,
    ToolCallRecord,
)
from tests.conftest import FakeLLMWithTools, MockAdzuna, adzuna_record

NOW = datetime(2026, 12, 14, tzinfo=UTC)
PLAN = SearchPlan(role="Data Analyst", title_variants=["Data Analyst"], city="Bangalore", country_code="in", currency="INR")


def p(pid, title="Data Analyst", company="Acme", days_ago=2, salary=None):
    return Posting(
        posting_id=pid, source_id=pid, title=title, normalized_title=normalize_title(title), company=company,
        normalized_company=company.lower() if company else None,
        created_at=NOW - timedelta(days=days_ago) if days_ago is not None else None,
        salary=salary or SalaryInfo(currency="INR"),
    )


# =============================================================================================
# Salary parsing and normalization
# =============================================================================================

@pytest.mark.parametrize("text,low,high,period", [
    ("$153.2k - $269.2k", 153_200, 269_200, SalaryPeriod.UNKNOWN),
    ("₹6,00,000 - ₹9,00,000 a year", 600_000, 900_000, SalaryPeriod.YEAR),
    ("10-15 LPA", 1_000_000, 1_500_000, SalaryPeriod.YEAR),
    ("12 lakh per annum", 1_200_000, 1_200_000, SalaryPeriod.YEAR),
    ("Rs. 8 L - 12 L", 800_000, 1_200_000, SalaryPeriod.UNKNOWN),
    ("₹50,000 a month", 50_000, 50_000, SalaryPeriod.MONTH),
    ("$25 - $30 an hour", 25, 30, SalaryPeriod.HOUR),
])
def test_parse_salary_text(text, low, high, period):
    parsed = parse_salary_text(text)
    assert (parsed.low, parsed.high, parsed.period) == (low, high, period)


def test_unparseable_salary_text():
    assert parse_salary_text("Competitive") is None
    assert parse_salary_text("") is None


@pytest.mark.parametrize("salary,currency,usable,annual_mid,note_part", [
    (SalaryInfo(raw_min=1_100_000, raw_max=1_800_000, currency="INR"), "INR", True, 1_450_000, "inferred as yearly"),
    (SalaryInfo(raw_min=45_000, raw_max=60_000, currency="INR"), "INR", True, 630_000, "x12"),
    (SalaryInfo(raw_min=300, raw_max=500, currency="INR"), "INR", False, None, "no plausible period"),
    (SalaryInfo(raw_text="$25 - $30 an hour"), "USD", False, None, "Hourly rate excluded"),
    (SalaryInfo(raw_text="$4,500 per week"), "USD", False, None, "Weekly"),
    (SalaryInfo(raw_text="£45,000 per annum"), "INR", False, None, "not converted"),
    (SalaryInfo(raw_text="₹50,000 a month"), "INR", True, 600_000, "Monthly figure x12"),
    (SalaryInfo(raw_text="$116k"), "USD", True, 116_000, "inferred"),
    (SalaryInfo(), "INR", False, None, "No salary given"),
])
def test_normalize_salary(salary, currency, usable, annual_mid, note_part):
    out = normalize_salary(salary, currency)
    assert out.usable is usable and out.annual_mid == annual_mid
    assert note_part.lower() in (out.note or "").lower()
    assert out.raw_text == salary.raw_text and out.raw_min == salary.raw_min  # original kept


def test_salary_stats_inclusive_quartiles_and_provenance():
    ps = [p(f"p{i}", salary=SalaryInfo(annual_mid=v, usable=True)) for i, v in enumerate([3e6, 1e6, 2e6, 5e6, 4e6])]
    stats = salary_stats(ps)
    assert (stats.count, stats.p25, stats.median, stats.p75) == (5, 2_000_000, 3_000_000, 4_000_000)
    assert stats.posting_ids == ["p1", "p2", "p0", "p4", "p3"]  # sorted by value: every number traces to postings


def test_salary_stats_single_and_empty():
    one = salary_stats([p("a", salary=SalaryInfo(annual_mid=1e6, usable=True))])
    assert one.median == one.p25 == one.p75 == 1_000_000
    assert salary_stats([p("b")]).count == 0


def test_compensation_separates_disclosed_from_predicted_and_counts_coverage():
    postings = normalize_salaries([
        p("d1", salary=SalaryInfo(raw_min=1_000_000, raw_max=1_400_000, currency="INR")),
        p("d2", salary=SalaryInfo(raw_min=1_600_000, raw_max=2_000_000, currency="INR")),
        p("h1", salary=SalaryInfo(raw_text="₹500 an hour")),                                     # stated, excluded
        p("pr", salary=SalaryInfo(raw_min=900_000, raw_max=900_000, currency="INR", is_predicted=True)),
        p("n1"), p("n2"),                                                                         # no salary
    ], "INR")
    comp = analyse_compensation(postings, currency="INR", sample_sufficient=True)
    assert comp.disclosed.count == 2 and comp.disclosed.median == 1_500_000
    assert comp.predicted.count == 1 and comp.predicted.median == 900_000
    assert comp.disclosed_any == 3 and comp.disclosure_rate == round(3 / 6, 3)
    assert comp.excluded_count == 1 and any("Hourly" in n for n in comp.exclusion_notes)
    assert comp.confidence.level == Confidence.LOW and comp.confidence.supporting_postings == 2


# =============================================================================================
# Confidence
# =============================================================================================

@pytest.mark.parametrize("n,expected", [(30, Confidence.HIGH), (29, Confidence.MEDIUM), (10, Confidence.MEDIUM), (9, Confidence.LOW)])
def test_demand_confidence_thresholds(n, expected):
    assert demand_confidence(n, True).level == expected


def test_insufficient_sample_lowers_confidence():
    assert demand_confidence(40, False).level == Confidence.MEDIUM
    assert demand_confidence(5, False).level == Confidence.LOW


def test_salary_confidence_uses_disclosed_count_and_spread():
    tight = SalaryStats(count=20, median=1_000_000, p25=900_000, p75=1_200_000)
    wide = SalaryStats(count=20, median=1_000_000, p25=500_000, p75=1_800_000)
    assert salary_confidence(tight, 200, True).level == Confidence.HIGH
    assert salary_confidence(wide, 200, True).level == Confidence.MEDIUM
    assert salary_confidence(SalaryStats(count=6, median=1, p25=1, p75=1), 200, True).level == Confidence.MEDIUM
    assert salary_confidence(SalaryStats(count=3, median=1, p25=1, p75=1), 200, True).level == Confidence.LOW


def test_skills_confidence_is_capped_and_needs_a_clear_leader():
    assert skills_confidence(100, 0.6, True).level == Confidence.MEDIUM
    assert skills_confidence(100, 0.05, True).level == Confidence.LOW
    assert skills_confidence(5, 0.5, True).level == Confidence.LOW


# =============================================================================================
# Demand
# =============================================================================================

def test_seniority_from_title():
    assert seniority_from_title("sr data analyst") == "senior"
    assert seniority_from_title("lead data analyst") == "lead"
    assert seniority_from_title("data analyst intern") == "intern"
    assert seniority_from_title("data analyst") is None


def test_api_total_prefers_core_title_in_first_round():
    attempts = [
        SearchAttempt(round=0, started_at=NOW, max_days_old=30, tool_calls=[
            ToolCallRecord(query="BI Analyst", page=1, max_days_old=30, total_available=300),
            ToolCallRecord(query="data analyst", page=1, max_days_old=30, total_available=61)]),
        SearchAttempt(round=1, started_at=NOW, max_days_old=60, tool_calls=[
            ToolCallRecord(query="Data Analyst", page=1, max_days_old=60, total_available=120)]),
    ]
    assert api_reported_total(attempts, "Data Analyst") == 61


def test_api_total_is_scaled_by_its_own_round_window_not_the_widest():
    """Live AI Intern run: total 14 came from the 30-day round, but broadening widened the
    window to 90 days, and the volume was wrongly read as ~5 a month."""
    attempts = [
        SearchAttempt(round=0, started_at=NOW, max_days_old=30, tool_calls=[
            ToolCallRecord(query="AI Intern", page=1, max_days_old=30, total_available=14)]),
        SearchAttempt(round=2, started_at=NOW, max_days_old=90, tool_calls=[
            ToolCallRecord(query="AI Intern", page=1, max_days_old=90, total_available=29)]),
    ]
    assert api_total_window(attempts) == 30
    d = demand(window_days=90, api_reported_total=14, api_total_window_days=30)
    assert volume_signal(d).value.startswith("~14 postings")


def test_demand_counts_employers_recency_and_seniority():
    postings = [p(f"a{i}", company="Cisco", days_ago=1) for i in range(3)] + [
        p("b", title="Senior Data Analyst", company="Oracle", days_ago=20),
        p("c", company=None, days_ago=None),
    ]
    skill_sets = {"c": PostingSkillSet(posting_id="c", seniority="mid")}
    d = analyse_demand(postings, plan=PLAN, attempts=[], duplicates_removed=4, skill_sets=skill_sets,
                       sample_sufficient=False, now=NOW)
    assert d.relevant_postings == 5 and d.unique_employers == 2 and d.duplicates_removed == 4
    assert d.postings_last_7_days == 3 and d.postings_last_30_days == 4 and d.unknown_dates == 1
    assert d.top_employers[0].company == "Cisco" and d.top_employers[0].share == 0.6
    assert d.seniority_distribution == {"any": 3, "senior": 1, "mid": 1}
    assert d.confidence.level == Confidence.LOW


# =============================================================================================
# Skills
# =============================================================================================

def test_skill_stats_count_once_per_posting_and_split_domain():
    def m(name, kind="technical"):
        return SkillMention(canonical=name, phrase=name.lower(), kind=kind, known=True)

    postings = [p(f"p{i}") for i in range(4)]
    sets = [
        PostingSkillSet(posting_id="p0", skills=[m("SQL"), m("Python"), m("Credit Risk", "domain")]),
        PostingSkillSet(posting_id="p1", skills=[m("SQL")]),
        PostingSkillSet(posting_id="p2", skills=[]),
        PostingSkillSet(posting_id="other", skills=[m("SQL")]),  # not a relevant posting: ignored
    ]
    s = analyse_skills(postings, sets, failed_ids=["p3", "zzz"], sample_sufficient=True)
    assert s.postings_analysed == 3 and s.postings_with_skills == 2
    assert [(x.skill, x.postings, x.share) for x in s.top_skills] == [("SQL", 2, 0.667), ("Python", 1, 0.333)]
    assert [x.skill for x in s.top_domain_knowledge] == ["Credit Risk"]
    assert s.failed_posting_ids == ["p3"]


# =============================================================================================
# Outlook rules
# =============================================================================================

def demand(**over) -> DemandAnalysis:
    base = dict(window_days=30, api_reported_total=60, relevant_postings=50, unique_employers=40, unique_records=50,
                duplicates_removed=0, postings_last_7_days=40, postings_last_30_days=50, top_employer_share=0.2,
                seniority_distribution={"senior": 20, "mid": 10, "any": 20},
                confidence=ConfidenceAssessment(level=Confidence.HIGH, supporting_postings=50, rationale="x"))
    base.update(over)
    return DemandAnalysis(**base)


COMP = CompensationAnalysis(currency="INR", total_postings=50, disclosed=SalaryStats(count=0), predicted=SalaryStats(count=0),
                            disclosure_rate=0.0, confidence=ConfidenceAssessment(level=Confidence.LOW, supporting_postings=0, rationale="x"))
SKILLS = SkillAnalysis(postings_analysed=50, postings_with_skills=40,
                       confidence=ConfidenceAssessment(level=Confidence.MEDIUM, supporting_postings=40, rationale="x"))


@pytest.mark.parametrize("score,label", [(-3, OutlookLabel.FAVOURABLE), (0, OutlookLabel.FAVOURABLE),
                                         (1, OutlookLabel.COMPETITIVE), (3, OutlookLabel.COMPETITIVE),
                                         (4, OutlookLabel.HARD_TO_FILL)])
def test_label_boundaries(score, label):
    assert label_for(score) == label


@pytest.mark.parametrize("total,window,points", [(300, 30, 2), (61, 30, 1), (100, 60, 1), (20, 30, 0), (5, 30, -1)])
def test_volume_signal_scales_to_30_days(total, window, points):
    assert volume_signal(demand(api_reported_total=total, window_days=window)).points == points


def test_recency_is_reported_but_never_scored():
    signal = recency_signal(demand(postings_last_7_days=50))
    assert signal.points == 0 and "100%" in signal.value and "newest first" in signal.note


def test_bangalore_like_market_is_competitive():
    # Mirrors the live Data Analyst / Bangalore shape: ~61/month, 40+ employers, all fresh,
    # senior-leaning (live: 15 of 19 postings with a stated level were senior/lead).
    decision = classify_outlook(demand(), COMP, SKILLS, sample_sufficient=True)
    assert decision.label == OutlookLabel.COMPETITIVE and decision.score == 3
    assert decision.score == sum(s.points for s in decision.signals)
    assert "not candidate supply" in decision.confidence.rationale


def test_very_high_senior_heavy_demand_is_hard_to_fill():
    d = demand(api_reported_total=400, seniority_distribution={"senior": 30, "lead": 5, "mid": 5})
    assert classify_outlook(d, COMP, SKILLS, True).label == OutlookLabel.HARD_TO_FILL


def test_thin_concentrated_market_is_favourable():
    d = demand(api_reported_total=8, relevant_postings=8, unique_employers=2, top_employer_share=0.9,
               postings_last_7_days=1, postings_last_30_days=8,
               seniority_distribution={"entry": 4, "mid": 2, "any": 2})
    decision = classify_outlook(d, COMP, SKILLS, sample_sufficient=False)
    assert decision.label == OutlookLabel.FAVOURABLE
    assert decision.confidence.level == Confidence.LOW


def test_insufficient_evidence_lowers_outlook_confidence():
    # No API total and no stated seniority: only employer competition can be scored.
    d = demand(api_reported_total=None, seniority_distribution={"any": 50})
    decision = classify_outlook(d, COMP, SKILLS, sample_sufficient=True)
    assert decision.confidence.level == Confidence.MEDIUM
    assert "too few signals" in decision.confidence.rationale


def test_pay_never_moves_the_score():
    comp = COMP.model_copy(update={"disclosed": SalaryStats(count=20, median=2_000_000, p25=1e6, p75=3e6)})
    with_pay = classify_outlook(demand(), comp, SKILLS, True)
    without = classify_outlook(demand(), COMP, SKILLS, True)
    assert with_pay.score == without.score


# =============================================================================================
# Through the graph
# =============================================================================================

def test_graph_produces_analysis_from_posting_data(adzuna_settings):
    from app.schemas import SkillBatchResult
    import re

    records = [adzuna_record(i, company=f"Employer {i}", salary=(1_000_000 + i * 10_000, 1_400_000 + i * 10_000) if i < 6 else None)
               for i in range(35)]
    skills = lambda prompt: SkillBatchResult(postings=[{"posting_id": pid, "skills": [{"phrase": "SQL"}]}
                                                       for pid in re.findall(r"posting_id: (\S+)", prompt)])
    llm = FakeLLMWithTools({"RequestInterpretation": [RequestInterpretation(role="Data Analyst", location_city="Bangalore", country_code="in", is_clear=True)],
                            "PlanDraft": [PlanDraft(title_variants=["Data Analyst"], strategy="x")],
                            "SkillBatchResult": [skills]},
                           tool_turns=[[{"args": {"query": "Data Analyst"}}]])
    runner = ScoutRunner(build_graph(llm, adzuna_settings, InMemorySaver(), jobs_source=MockAdzuna(default=records, total=35).client(adzuna_settings)))
    view = runner.resume(runner.start(HiringRequest(role="Data Analyst", location="Bangalore")).thread_id, True)

    comp, dem, sk, out = (view.values[k] for k in ("compensation", "demand", "skills", "outlook"))
    assert view.status == "completed" and view.stage == "write_brief"
    assert comp["disclosed"]["count"] == 6 and comp["disclosure_rate"] == round(6 / 35, 3)
    assert comp["disclosed"]["median"] == 1_225_000  # mid-points 1.2M..1.25M step 10k -> median of 6
    assert dem["relevant_postings"] == 35 and dem["api_reported_total"] == 35
    assert sk["top_skills"][0]["skill"] == "SQL" and sk["top_skills"][0]["postings"] == 35
    assert out["label"] in {"Favourable", "Competitive", "Hard to fill"}

"""Phase 4: relevance (rules + LLM), skill taxonomy, batched Send extraction and failure isolation."""

from __future__ import annotations

import re

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.graph.builder import build_graph
from app.graph.nodes.extraction import validate_skills
from app.graph.nodes.relevance import validate_relevance
from app.graph.runner import ScoutRunner
from app.llm.client import LLMError
from app.processing.relevance import evidence_is_grounded, fallback_verdict, rule_verdict
from app.processing.skills import canonical_skill, mentioned_in
from app.processing.text import normalize_title
from app.schemas import (
    HiringRequest,
    PlanDraft,
    Posting,
    RelevanceBatchResult,
    RequestInterpretation,
    RunStatus,
    SearchPlan,
    SkillBatchResult,
)
from tests.conftest import FakeLLMWithTools, MockAdzuna, adzuna_record

PLAN = SearchPlan(role="Data Analyst", title_variants=["Data Analyst", "BI Analyst"], city="Bangalore",
                  country_code="in", exclude_terms=["intern"])


def posting(pid: str, title: str, description: str = "We need SQL and Python skills.") -> Posting:
    return Posting(posting_id=pid, source_id=pid, title=title, normalized_title=normalize_title(title), description=description)


def ids_in(prompt: str) -> list[str]:
    return re.findall(r"posting_id: (\S+)", prompt)


# =============================================================================================
# Relevance rules (titles taken from the live Bangalore check)
# =============================================================================================

@pytest.mark.parametrize("title,expected", [
    ("Senior Data Analyst", True),
    ("Sr. Data Analyst", True),
    ("Data Analyst II", True),
    ("(Senior) Data Analyst", True),
    ("BI Analyst - Power Platform", True),
    ("Data Engineer", False),
    ("Senior Data Scientist", False),
    ("Data Analyst Intern", False),          # excluded term wins over the phrase match
    ("Analyst, Data Management", None),      # words present but reordered -> LLM decides
    ("Technical Business Analyst - Data & Digital", None),
])
def test_rule_verdicts(title, expected):
    verdict = rule_verdict(posting("p", title), PLAN)
    assert (None if verdict is None else verdict.relevant) is expected
    if verdict is not None:
        assert verdict.method == "rule" and verdict.evidence == title


def test_fallback_requires_every_role_word_in_title():
    assert fallback_verdict(posting("a", "Analyst, Data Management"), PLAN).relevant
    assert not fallback_verdict(posting("b", "Reporting Analyst"), PLAN).relevant


def test_evidence_must_be_copied_from_the_posting():
    p = posting("p", "Data Analyst", "Strong SQL   and Excel required.")
    assert evidence_is_grounded("strong sql and excel", p)
    assert not evidence_is_grounded("5+ years of Tableau", p)
    assert not evidence_is_grounded(None, p)


def test_validate_relevance_rejects_unknown_ids_and_ungrounded_evidence():
    batch = [posting("a", "Analyst, Data Management"), posting("b", "Data Ops Analyst")]
    result = RelevanceBatchResult(verdicts=[
        {"posting_id": "a", "relevant": True, "reason": "x", "confidence": "Medium", "evidence": "Data Management"},
        {"posting_id": "a", "relevant": False, "reason": "dup", "confidence": "Low"},
        {"posting_id": "zzz", "relevant": True, "reason": "invented", "confidence": "High"},
        {"posting_id": "b", "relevant": True, "reason": "x", "confidence": "Low", "evidence": "made-up quote"},
    ])
    verdicts, missing, unknown = validate_relevance(result, batch)
    assert set(verdicts) == {"a", "b"} and verdicts["a"].relevant  # first verdict wins
    assert verdicts["a"].evidence == "Data Management" and verdicts["b"].evidence is None
    assert unknown == ["zzz"] and missing == []


# =============================================================================================
# Skill taxonomy
# =============================================================================================

@pytest.mark.parametrize("phrase,canonical,known", [
    ("Postgres", "PostgreSQL", True),
    ("postgre sql", "PostgreSQL", True),
    ("power-bi", "Power BI", True),
    ("MS Excel", "Excel", True),
    ("Amazon Web Services", "AWS", True),
    ("JS", "JavaScript", True),
    ("Looker Studio", "Looker Studio", True),
    ("Looker", "Looker", True),
    ("Alteryx Designer", "Alteryx Designer", False),
    ("Power BI Development", "Power BI", True),
    ("SQL skills", "SQL", True),
    ("PL/SQL", "Oracle Database", True),
    ("Credit Risk", "Credit Risk", False),
])
def test_canonical_skill(phrase, canonical, known):
    assert canonical_skill(phrase) == (canonical, known)


def test_generic_phrases_are_discarded():
    batch = [posting("a", "Data Analyst", "Build reports and insights using SQL. Programmer mindset, modelling.")]
    result = SkillBatchResult(postings=[{"posting_id": "a", "skills": [
        {"phrase": "reports"}, {"phrase": "insights"}, {"phrase": "programmer"}, {"phrase": "modelling"}, {"phrase": "SQL"}]}])
    sets, _, _ = validate_skills(result, batch)
    assert [m.canonical for m in sets[0].skills] == ["SQL"]


def test_similar_unknown_skills_are_not_merged():
    assert canonical_skill("Snowpark")[0] != canonical_skill("Snowflake")[0]


def test_mentioned_in_uses_word_boundaries_and_aliases():
    p = posting("p", "Data Analyst", "Experience with Postgres, R and power-bi dashboards.")
    assert mentioned_in(p, "PostgreSQL", "PostgreSQL")     # alias 'postgres' is in the text
    assert mentioned_in(p, "R", "R")
    assert mentioned_in(p, "Power BI", "Power BI")
    assert not mentioned_in(p, "Tableau", "Tableau")
    assert not mentioned_in(posting("q", "Data Analyst", "Strong reporting skills"), "R", "R")  # 'r' inside words


def test_validate_skills_dedupes_drops_hallucinations_and_unknown_ids():
    batch = [posting("a", "Data Analyst", "Postgres and PostgreSQL tuning, Excel, Python."), posting("b", "Data Analyst")]
    result = SkillBatchResult(postings=[
        {"posting_id": "a", "seniority": "mid", "skills": [
            {"phrase": "Postgres", "evidence": "Postgres and PostgreSQL"},
            {"phrase": "PostgreSQL"},                 # same canonical -> counted once
            {"phrase": "Excel"},
            {"phrase": "Tableau"},                    # not in the text -> dropped
        ]},
        {"posting_id": "ghost", "skills": [{"phrase": "SQL"}]},
    ])
    sets, missing, unknown = validate_skills(result, batch)
    assert missing == ["b"] and unknown == 1
    a = sets[0]
    assert [s.canonical for s in a.skills] == ["PostgreSQL", "Excel"]
    assert a.skills[0].evidence == "Postgres and PostgreSQL"
    assert a.dropped_phrases == ["Tableau"]


# =============================================================================================
# Through the graph
# =============================================================================================

CLEAR = RequestInterpretation(role="Data Analyst", location_city="Bangalore", country_code="in", is_clear=True)
DRAFT = PlanDraft(title_variants=["Data Analyst"], strategy="Core title.")


def skills_for(prompt: str) -> SkillBatchResult:
    return SkillBatchResult(postings=[{"posting_id": pid, "seniority": "mid", "skills": [{"phrase": "SQL"}, {"phrase": "Python"}]}
                                      for pid in ids_in(prompt)])


def relevant_for(prompt: str) -> RelevanceBatchResult:
    return RelevanceBatchResult(verdicts=[{"posting_id": pid, "relevant": True, "reason": "analyst work", "confidence": "Medium"}
                                          for pid in ids_in(prompt)])


def run(settings, records, script_extra, pages=None):
    script = {"RequestInterpretation": [CLEAR], "PlanDraft": [DRAFT], **script_extra}
    llm = FakeLLMWithTools(script, tool_turns=[[{"args": {"query": "Data Analyst"}}]])
    api = MockAdzuna(default=records, pages=pages)
    runner = ScoutRunner(build_graph(llm, settings, InMemorySaver(), jobs_source=api.client(settings)))
    tid = runner.start(HiringRequest(role="Data Analyst", location="Bangalore")).thread_id
    return runner.resume(tid, True), llm, runner


def recs(n, title="Data Analyst", offset=0):
    return [adzuna_record(offset + i, title=title, company=f"Employer {offset + i}") for i in range(n)]


def test_rules_decide_clear_titles_and_llm_sees_only_uncertain(adzuna_settings):
    records = recs(32) + recs(3, title="Analyst, Data Management", offset=100) + recs(5, title="Data Engineer", offset=200)
    view, llm, _ = run(adzuna_settings, records, {"RelevanceBatchResult": [relevant_for], "SkillBatchResult": [skills_for]})

    relevance_prompts = [u for name, u in llm.calls if name == "RelevanceBatchResult"]
    assert len(relevance_prompts) == 1 and len(ids_in(relevance_prompts[0])) == 3
    assert view.values["relevant_postings"] == 35   # 32 by rule + 3 by LLM; 5 engineers rejected by rule
    assert view.status == RunStatus.COMPLETED


def test_sufficiency_counts_relevant_not_retrieved(adzuna_settings):
    # 40 postings, but only 20 are analysts -> below the minimum of 30 -> broaden.
    records = recs(20) + recs(20, title="Data Engineer", offset=100)
    view, _, _ = run(adzuna_settings, records, {"SkillBatchResult": [skills_for]})
    attempts = view.values["search_attempts"]
    assert len(attempts) == 3
    assert [a["relevant_after_round"] for a in attempts] == [20, 20, 20]
    assert view.values["postings_collected"] == 40 and view.values["relevant_postings"] == 20


def test_relevance_model_skipping_ids_retries_then_marks_unassessed(adzuna_settings):
    records = recs(31) + recs(2, title="Analyst, Data Management", offset=100)

    def skip_one(prompt):
        pids = ids_in(prompt)
        return RelevanceBatchResult(verdicts=[{"posting_id": pid, "relevant": True, "reason": "ok", "confidence": "Low"}
                                              for pid in pids if pid != "adz_1101"] +
                                             [{"posting_id": "adz_9999", "relevant": True, "reason": "invented", "confidence": "High"}])

    view, llm, runner = run(adzuna_settings, records, {"RelevanceBatchResult": [skip_one], "SkillBatchResult": [skills_for]})
    assert llm.counts["RelevanceBatchResult"] == 2  # original + targeted retry
    state = runner.graph.get_state(runner._config(view.thread_id)).values
    assert state["relevance"]["adz_1101"].method == "unassessed" and not state["relevance"]["adz_1101"].relevant
    assert "adz_9999" not in state["relevance"]
    assert any("could not be assessed" in e for e in view.errors)
    assert any("do not exist" in e for e in view.errors)


def test_relevance_outage_uses_strict_fallback(adzuna_settings):
    records = recs(30) + recs(2, title="Analyst, Data Management", offset=100) + recs(2, title="Reporting Analyst", offset=200)
    view, _, _ = run(adzuna_settings, records, {"RelevanceBatchResult": [LLMError("quota")], "SkillBatchResult": [skills_for]})
    assert view.values["relevant_postings"] == 32
    assert any("strict title rule" in e for e in view.errors)


def test_skill_extraction_fans_out_in_batches(adzuna_settings):
    view, llm, runner = run(adzuna_settings, recs(40), {"SkillBatchResult": [skills_for]})
    prompts = [u for name, u in llm.calls if name == "SkillBatchResult"]
    assert sorted(len(ids_in(p)) for p in prompts) == [10, 15, 15]   # batch size 15
    assert view.values["skills_extracted_for"] == 40 and view.values["skill_failures"] == 0
    state = runner.graph.get_state(runner._config(view.thread_id)).values
    assert {s.canonical for s in state["skill_results"][0].skills} == {"SQL", "Python"}


def test_failed_batch_is_split_and_good_postings_kept(adzuna_settings):
    bad = "adz_1003"

    def flaky(prompt):
        if bad in ids_in(prompt):
            raise LLMError("malformed output")
        return skills_for(prompt)

    view, _, _ = run(adzuna_settings, recs(40), {"SkillBatchResult": [flaky]})
    # Batch with the bad posting (15) splits into 7 + 8; only the half containing it fails.
    assert view.values["skill_failures"] == 7
    assert view.values["skills_extracted_for"] == 33
    assert view.status == RunStatus.COMPLETED
    assert any("excluded from skill counts" in e for e in view.errors)


def test_skipped_postings_get_one_retry(adzuna_settings):
    calls = {"n": 0}

    def skip_first_time(prompt):
        calls["n"] += 1
        pids = ids_in(prompt)
        if calls["n"] == 1:
            pids = pids[:-2]  # model "forgets" the last two postings
        return SkillBatchResult(postings=[{"posting_id": p, "skills": [{"phrase": "SQL"}]} for p in pids])

    view, _, _ = run(adzuna_settings, recs(31), {"SkillBatchResult": [skip_first_time]})
    assert view.values["skills_extracted_for"] == 31 and view.values["skill_failures"] == 0


def test_more_than_200_postings_stay_within_batch_limits(adzuna_settings):
    """230 relevant postings (one oversized mock page keeps the test fast) -> 16 batches of <=15."""
    view, llm, _ = run(adzuna_settings, recs(230), {"SkillBatchResult": [skills_for]})
    prompts = [u for name, u in llm.calls if name == "SkillBatchResult"]
    assert view.values["relevant_postings"] == 230
    assert len(prompts) == 16 and max(len(ids_in(p)) for p in prompts) <= 15
    assert view.values["skills_extracted_for"] == 230


def test_runner_passes_max_concurrency(adzuna_settings):
    runner = ScoutRunner(object(), max_concurrency=3)
    assert runner._config("t")["max_concurrency"] == 3

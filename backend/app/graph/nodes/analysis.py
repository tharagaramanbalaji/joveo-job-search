"""Market analysis node: demand, compensation, skills, confidence and the outlook rules.

Pure Python over the relevant postings. The brief (Phase 6) explains these numbers but never
computes or changes them.
"""

from __future__ import annotations

import logging

from app.analysis.market import analyse_compensation, analyse_demand, analyse_skills, normalize_salaries
from app.analysis.outlook import classify_outlook
from app.graph.nodes.extraction import relevant_postings
from app.graph.state import ScoutState
from app.schemas import RunStatus

log = logging.getLogger(__name__)


def analyse_market(state: ScoutState) -> dict:
    plan = state["plan"]
    postings = normalize_salaries(relevant_postings(state), plan.currency)
    sufficient = len(postings) >= plan.min_relevant_postings
    skill_sets = state.get("skill_results") or []

    demand = analyse_demand(
        postings,
        plan=plan,
        attempts=state.get("search_attempts") or [],
        duplicates_removed=state.get("duplicates_removed", 0),
        skill_sets={s.posting_id: s for s in skill_sets},
        sample_sufficient=sufficient,
    )
    compensation = analyse_compensation(postings, currency=plan.currency, sample_sufficient=sufficient)
    skills = analyse_skills(postings, skill_sets, state.get("failed_skill_posting_ids") or [], sample_sufficient=sufficient)
    outlook = classify_outlook(demand, compensation, skills, sufficient)
    log.info(
        "Analysis: %d relevant, %d disclosed salaries, outlook=%s (score %s, %s confidence)",
        len(postings), compensation.disclosed.count, outlook.label.value, outlook.score, outlook.confidence.level.value,
    )
    return {
        "postings": {p.posting_id: p for p in postings},  # salaries now normalized, kept for evidence
        "sample_sufficient": sufficient,
        "demand": demand,
        "compensation": compensation,
        "skills": skills,
        "outlook": outlook,
        "status": RunStatus.COMPLETED,
        "stage": "analyse",
    }

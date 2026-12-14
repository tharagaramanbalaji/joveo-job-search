"""Hiring-outlook rules engine (decision D41). Transparent, deterministic, unit-tested.

Job postings measure EMPLOYER DEMAND, not candidate supply. So the label describes how hard
the hiring market is likely to be from the employer side (how many employers compete for the
profile and how experienced the profile is), and the brief must say so. It never claims a
talent shortage.

Scored signals (points): volume (-1..+2), employer competition (-1..+1), experience sought
(-1..+1). Total maps to one label:
    score <= 0 -> Favourable    1..3 -> Competitive    4 -> Hard to fill
"Hard to fill" therefore needs every scored signal at its strongest.

Recency and pay are reported but never scored: results arrive newest-first, so a retrieved sample
always looks fresh (live Bangalore data would have gained +1 from sampling alone), and disclosed
pay has no external benchmark to compare against.
"""

from __future__ import annotations

from app.analysis.confidence import by_count, downgrade
from app.schemas import (
    CompensationAnalysis,
    Confidence,
    ConfidenceAssessment,
    DemandAnalysis,
    OutlookDecision,
    OutlookLabel,
    OutlookSignal,
    SkillAnalysis,
)

# Monthly posting volume for the core title in the city (title-only matches, before relevance).
VOLUME_VERY_HIGH = 150
VOLUME_HIGH = 50
VOLUME_LOW = 15
# Employer competition
MANY_EMPLOYERS = 20
SPREAD_TOP5_SHARE = 0.35
CONCENTRATED_TOP5_SHARE = 0.6
# Experience mix
SENIOR_HEAVY = 0.6
JUNIOR_HEAVY = 0.3
MIN_SCORED_SIGNALS = 2


def label_for(score: int) -> OutlookLabel:
    if score <= 0:
        return OutlookLabel.FAVOURABLE
    if score <= 3:
        return OutlookLabel.COMPETITIVE
    return OutlookLabel.HARD_TO_FILL


def volume_signal(demand: DemandAnalysis) -> OutlookSignal:
    total = demand.api_reported_total
    if total is None:
        return OutlookSignal(name="Posting volume", value="unknown", points=0, note="The jobs API reported no total")
    monthly = round(total * 30 / max(demand.api_total_window_days or demand.window_days, 1))
    if monthly >= VOLUME_VERY_HIGH:
        points, note = 2, f">= {VOLUME_VERY_HIGH} a month: very high demand"
    elif monthly >= VOLUME_HIGH:
        points, note = 1, f"{VOLUME_HIGH}-{VOLUME_VERY_HIGH - 1} a month: high demand"
    elif monthly >= VOLUME_LOW:
        points, note = 0, f"{VOLUME_LOW}-{VOLUME_HIGH - 1} a month: moderate demand"
    else:
        points, note = -1, f"< {VOLUME_LOW} a month: low demand"
    return OutlookSignal(name="Posting volume", value=f"~{monthly} postings / 30 days (API total for the core search)", points=points, note=note)


def competition_signal(demand: DemandAnalysis) -> OutlookSignal:
    share = demand.top_employer_share or 0.0
    value = f"{demand.unique_employers} employers; top 5 hold {share:.0%} of postings"
    if demand.unique_employers >= MANY_EMPLOYERS and share <= SPREAD_TOP5_SHARE:
        return OutlookSignal(name="Employer competition", value=value, points=1, note="Many employers chasing the same profile")
    if share >= CONCENTRATED_TOP5_SHARE:
        return OutlookSignal(name="Employer competition", value=value, points=-1, note="Demand concentrated in a few employers")
    return OutlookSignal(name="Employer competition", value=value, points=0, note="Mixed employer spread")


def recency_signal(demand: DemandAnalysis) -> OutlookSignal:
    """Informational only (see module docstring): the share of fresh postings reflects the
    newest-first sampling as much as the market."""
    dated = demand.relevant_postings - demand.unknown_dates
    if not dated:
        return OutlookSignal(name="Posting recency", value="no dates", points=0, note="Informational")
    fresh = demand.postings_last_7_days / dated
    return OutlookSignal(
        name="Posting recency", value=f"{fresh:.0%} posted in the last 7 days (median age {demand.median_age_days} days)",
        points=0, note="Informational: results are sorted newest first, so this is not scored",
    )


def experience_signal(demand: DemandAnalysis) -> tuple[OutlookSignal, bool]:
    dist = demand.seniority_distribution
    known = sum(v for k, v in dist.items() if k != "any")
    if known < 5:
        return OutlookSignal(name="Experience sought", value="too few postings state seniority", points=0, note="Not scored"), False
    senior = (dist.get("senior", 0) + dist.get("lead", 0)) / known
    junior = (dist.get("entry", 0) + dist.get("intern", 0)) / known
    value = f"{senior:.0%} senior/lead, {junior:.0%} entry-level (of {known} with a stated level)"
    if senior >= SENIOR_HEAVY:
        return OutlookSignal(name="Experience sought", value=value, points=1, note="Mostly experienced hires: a smaller pool to compete for"), True
    if junior >= JUNIOR_HEAVY:
        return OutlookSignal(name="Experience sought", value=value, points=-1, note="Many entry-level openings: a wider pool"), True
    return OutlookSignal(name="Experience sought", value=value, points=0, note="Mixed levels"), True


def pay_signal(comp: CompensationAnalysis) -> OutlookSignal:
    """Informational only: with no external benchmark, disclosed pay cannot say whether offers
    are high or low for the market, so it never moves the score."""
    d = comp.disclosed
    value = (f"median {comp.currency} {d.median:,.0f}/yr from {d.count} disclosed salaries" if d.count
             else "no usable disclosed salaries")
    return OutlookSignal(name="Pay signal", value=value, points=0, note="Informational: no benchmark to compare against")


def classify_outlook(demand: DemandAnalysis, comp: CompensationAnalysis, skills: SkillAnalysis,
                     sample_sufficient: bool) -> OutlookDecision:
    volume = volume_signal(demand)
    competition = competition_signal(demand)
    experience, experience_scored = experience_signal(demand)
    signals = [volume, competition, experience, recency_signal(demand), pay_signal(comp)]
    score = sum(s.points for s in signals)
    label = label_for(score)

    scored = 1 + int(experience_scored) + int(demand.api_reported_total is not None)
    level = by_count(demand.relevant_postings)
    reasons = [f"{demand.relevant_postings} relevant postings", f"{scored} of 3 demand signals could be scored"]
    if scored < MIN_SCORED_SIGNALS and level != Confidence.LOW:
        level = downgrade(level)
        reasons.append("lowered: too few signals")
    if not sample_sufficient and level != Confidence.LOW:
        level = downgrade(level)
        reasons.append("lowered: sample below the minimum")
    reasons.append("measures employer demand, not candidate supply")
    return OutlookDecision(
        label=label,
        score=score,
        signals=signals,
        confidence=ConfidenceAssessment(level=level, supporting_postings=demand.relevant_postings, rationale="; ".join(reasons)),
    )

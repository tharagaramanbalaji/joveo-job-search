"""Confidence tags (High / Medium / Low), computed in Python and explained in words.

Thresholds (decision D40) differ by dimension because the evidence differs:

* Demand: counts of relevant postings. High >= 30 (the sample minimum), Medium 10-29, Low < 10.
* Compensation: counts of postings WITH a usable disclosed salary, not of all postings.
  Each disclosed salary is a direct observation, so the bar is lower: High >= 15 with a
  consistent spread (IQR <= 60% of the median), Medium 5-14 (or >= 15 but widely spread), Low < 5.
* Skills: capped at Medium. Adzuna descriptions are 500-character snippets (verified live), so
  frequencies are systematically incomplete even with many postings.
* Any dimension drops one level when the overall sample is below the minimum.
"""

from __future__ import annotations

from app.schemas import Confidence, ConfidenceAssessment, SalaryStats

HIGH_POSTINGS = 30
MEDIUM_POSTINGS = 10
HIGH_SALARIES = 15
MEDIUM_SALARIES = 5
MAX_CONSISTENT_SPREAD = 0.6

_ORDER = [Confidence.LOW, Confidence.MEDIUM, Confidence.HIGH]


def downgrade(level: Confidence) -> Confidence:
    return _ORDER[max(0, _ORDER.index(level) - 1)]


def cap(level: Confidence, ceiling: Confidence) -> Confidence:
    return _ORDER[min(_ORDER.index(level), _ORDER.index(ceiling))]


def by_count(n: int, *, high: int = HIGH_POSTINGS, medium: int = MEDIUM_POSTINGS) -> Confidence:
    if n >= high:
        return Confidence.HIGH
    if n >= medium:
        return Confidence.MEDIUM
    return Confidence.LOW


def demand_confidence(relevant: int, sample_sufficient: bool) -> ConfidenceAssessment:
    level = by_count(relevant)
    why = f"{relevant} relevant postings (High >= {HIGH_POSTINGS}, Medium >= {MEDIUM_POSTINGS})"
    if not sample_sufficient and level != Confidence.LOW:
        level, why = downgrade(level), why + "; lowered because the sample is below the minimum"
    return ConfidenceAssessment(level=level, supporting_postings=relevant, rationale=why)


def salary_confidence(stats: SalaryStats, total: int, sample_sufficient: bool) -> ConfidenceAssessment:
    n = stats.count
    level = by_count(n, high=HIGH_SALARIES, medium=MEDIUM_SALARIES)
    why = f"{n} of {total} postings disclose a usable salary (High >= {HIGH_SALARIES}, Medium >= {MEDIUM_SALARIES})"
    if level == Confidence.HIGH and stats.median:
        spread = (stats.p75 - stats.p25) / stats.median
        if spread > MAX_CONSISTENT_SPREAD:
            level, why = Confidence.MEDIUM, why + f"; spread is wide (IQR = {spread:.0%} of median)"
    if not sample_sufficient and level != Confidence.LOW:
        level, why = downgrade(level), why + "; lowered because the sample is below the minimum"
    return ConfidenceAssessment(level=level, supporting_postings=n, rationale=why)


def skills_confidence(postings_with_skills: int, top_share: float | None, sample_sufficient: bool) -> ConfidenceAssessment:
    level = cap(by_count(postings_with_skills), Confidence.MEDIUM)
    why = (f"{postings_with_skills} postings with extracted skills; capped at Medium because descriptions "
           "are 500-character snippets, so skill mentions are undercounted")
    if top_share is not None and top_share < 0.1 and level != Confidence.LOW:
        level, why = downgrade(level), why + "; no skill appears in 10% or more of postings"
    if not sample_sufficient and level != Confidence.LOW:
        level, why = downgrade(level), why + "; lowered because the sample is below the minimum"
    return ConfidenceAssessment(level=level, supporting_postings=postings_with_skills, rationale=why)

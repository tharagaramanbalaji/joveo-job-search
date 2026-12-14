"""Demand, compensation and skill statistics over the relevant postings. Pure functions."""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import UTC, datetime

from app.analysis.confidence import demand_confidence, salary_confidence, skills_confidence
from app.analysis.salary import normalize_salary, salary_stats
from app.processing.skills import skill_key
from app.schemas import (
    CompensationAnalysis,
    DemandAnalysis,
    EmployerCount,
    Posting,
    PostingSkillSet,
    SearchAttempt,
    SearchPlan,
    Seniority,
    SkillAnalysis,
    SkillStat,
)

TOP_EMPLOYERS = 10
TOP_SKILLS = 15
DOMAIN_KINDS = {"domain", "qualification"}

_SENIORITY_RULES = [
    (re.compile(r"\b(intern|internship|trainee)\b"), Seniority.INTERN),
    (re.compile(r"\b(junior|jr|entry|graduate|fresher)\b"), Seniority.ENTRY),
    (re.compile(r"\b(principal|staff|head|director|vp|vice president)\b"), Seniority.LEAD),
    (re.compile(r"\b(lead|manager|avp|assistant vice president)\b"), Seniority.LEAD),
    (re.compile(r"\b(senior|sr|iii|iv)\b"), Seniority.SENIOR),
]


def seniority_from_title(normalized_title: str) -> Seniority | None:
    for pattern, level in _SENIORITY_RULES:
        if pattern.search(normalized_title):
            return level
    return None


def api_reported_total(attempts: list[SearchAttempt], role: str) -> int | None:
    """Largest total the API reported for the core title in the first round (market volume signal)."""
    totals = [c.total_available for a in attempts if a.round == 0 for c in a.tool_calls
              if c.total_available is not None and not c.error and c.query.lower().strip() == role.lower().strip()]
    if not totals:
        totals = [c.total_available for a in attempts if a.round == 0 for c in a.tool_calls
                  if c.total_available is not None and not c.error]
    return max(totals) if totals else None


def api_total_window(attempts: list[SearchAttempt]) -> int | None:
    """The date window the API total was counted over: the first round's, not the widest one."""
    first = [a.max_days_old for a in attempts if a.round == 0]
    return first[0] if first else None


def analyse_demand(
    postings: list[Posting],
    *,
    plan: SearchPlan,
    attempts: list[SearchAttempt],
    duplicates_removed: int,
    skill_sets: dict[str, PostingSkillSet],
    sample_sufficient: bool,
    now: datetime | None = None,
) -> DemandAnalysis:
    now = now or datetime.now(UTC)
    ages = [(now - p.created_at).total_seconds() / 86400 for p in postings if p.created_at]
    employers = Counter(p.normalized_company or "unknown" for p in postings)
    display = {}
    for p in postings:
        display.setdefault(p.normalized_company or "unknown", p.company or "Unknown employer")
    n = len(postings)
    top = [EmployerCount(company=display[c], postings=k, share=round(k / n, 3)) for c, k in employers.most_common(TOP_EMPLOYERS)]
    top5 = sum(k for _, k in employers.most_common(5))

    seniority = Counter()
    for p in postings:
        level = seniority_from_title(p.normalized_title)
        if level is None and p.posting_id in skill_sets:
            level = skill_sets[p.posting_id].seniority
        seniority[(level or Seniority.ANY).value] += 1

    titles = Counter(p.normalized_title for p in postings)
    window = max((a.max_days_old for a in attempts), default=plan.max_days_old)
    named_employers = len([c for c in employers if c != "unknown"])
    return DemandAnalysis(
        window_days=window,
        api_reported_total=api_reported_total(attempts, plan.role),
        api_total_window_days=api_total_window(attempts),
        relevant_postings=n,
        unique_employers=named_employers,
        unique_records=n,
        duplicates_removed=duplicates_removed,
        postings_last_7_days=sum(1 for a in ages if a <= 7),
        postings_last_30_days=sum(1 for a in ages if a <= 30),
        unknown_dates=n - len(ages),
        median_age_days=round(statistics.median(ages), 1) if ages else None,
        top_employers=top,
        top_employer_share=round(top5 / n, 3) if n else None,
        title_distribution=dict(titles.most_common(10)),
        seniority_distribution=dict(seniority.most_common()),
        confidence=demand_confidence(n, sample_sufficient),
    )


def normalize_salaries(postings: list[Posting], currency: str) -> list[Posting]:
    return [p.model_copy(update={"salary": normalize_salary(p.salary, currency)}) for p in postings]


def analyse_compensation(postings: list[Posting], *, currency: str, sample_sufficient: bool) -> CompensationAnalysis:
    """``postings`` must already have normalized salaries (``normalize_salaries``)."""
    disclosed = [p for p in postings if not p.salary.is_predicted]
    predicted = [p for p in postings if p.salary.is_predicted]
    stated = [p for p in disclosed if p.salary.raw_min or p.salary.raw_max or p.salary.raw_text]
    excluded = [p for p in postings if (p.salary.raw_min or p.salary.raw_max or p.salary.raw_text) and not p.salary.usable]
    disclosed_stats = salary_stats(disclosed)
    notes = sorted({p.salary.note for p in excluded if p.salary.note})
    return CompensationAnalysis(
        currency=currency,
        total_postings=len(postings),
        disclosed_any=len(stated),
        disclosed=disclosed_stats,
        predicted=salary_stats(predicted),
        disclosure_rate=round(len(stated) / len(postings), 3) if postings else 0.0,
        excluded_count=len(excluded),
        exclusion_notes=notes,
        confidence=salary_confidence(disclosed_stats, len(postings), sample_sufficient),
    )


def analyse_skills(
    postings: list[Posting],
    skill_sets: list[PostingSkillSet],
    failed_ids: list[str],
    *,
    sample_sufficient: bool,
) -> SkillAnalysis:
    relevant_ids = {p.posting_id for p in postings}
    sets = [s for s in skill_sets if s.posting_id in relevant_ids]
    analysed = len(sets)
    counts: Counter[str] = Counter()
    kinds: dict[str, Counter] = defaultdict(Counter)
    variants: dict[str, set[str]] = defaultdict(set)
    examples: dict[str, list[str]] = defaultdict(list)
    names: dict[str, Counter] = defaultdict(Counter)
    for s in sets:
        seen: set[str] = set()
        for m in s.skills:
            key = skill_key(m.canonical)  # merges case variants of unknown skills
            if key in seen:
                continue
            seen.add(key)
            names[key][m.canonical] += 1
            counts[key] += 1
            kinds[key][m.kind] += 1
            variants[key].add(m.phrase)
            if len(examples[key]) < 5:
                examples[key].append(s.posting_id)

    def stat(key: str) -> SkillStat:
        name = max(names[key].items(), key=lambda kv: (kv[1], kv[0] != kv[0].lower()))[0]
        return SkillStat(
            skill=name, kind=kinds[key].most_common(1)[0][0], postings=counts[key],
            share=round(counts[key] / analysed, 3) if analysed else 0.0,
            variants_seen=sorted(variants[key]), example_posting_ids=examples[key],
        )

    ranked = [stat(name) for name, _ in counts.most_common()]
    technical = [s for s in ranked if s.kind not in DOMAIN_KINDS][:TOP_SKILLS]
    domain = [s for s in ranked if s.kind in DOMAIN_KINDS][:8]
    with_skills = sum(1 for s in sets if s.skills)
    return SkillAnalysis(
        postings_analysed=analysed,
        postings_with_skills=with_skills,
        top_skills=technical,
        top_domain_knowledge=domain,
        failed_posting_ids=sorted(set(failed_ids) & relevant_ids),
        confidence=skills_confidence(with_skills, technical[0].share if technical else None, sample_sufficient),
    )

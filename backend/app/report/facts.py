"""Facts: the only numbers the brief may state (decision D43).

Python turns the analysis into short, numbered statements, each carrying its confidence level,
the count of supporting postings and the posting IDs behind it. The LLM may reword a fact for a
recruiter but cannot add numbers: ``numbers_in`` / ``ungrounded_numbers`` check every digit it
writes against the digits that appear in the facts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.schemas import (
    CompensationAnalysis,
    Confidence,
    DemandAnalysis,
    OutlookDecision,
    Posting,
    SalaryStats,
    SearchPlan,
    SkillAnalysis,
)

SYMBOLS = {"INR": "₹", "USD": "$", "GBP": "£", "EUR": "€"}
# Small whole numbers read naturally in prose ("top 5", "two thirds") and carry no claim.
FREE_NUMBERS = {str(n) for n in range(0, 11)}


@dataclass
class Fact:
    id: str
    dimension: str
    text: str
    confidence: Confidence
    supporting_postings: int
    evidence: list[str] = field(default_factory=list)
    caveat: str | None = None


def money(value: float | None, currency: str) -> str:
    if value is None:
        return "n/a"
    if currency == "INR":
        return f"₹{round(value / 1e5, 2):g} lakh"
    return f"{SYMBOLS.get(currency, currency + ' ')}{value:,.0f}"


def pct(x: float | None) -> str:
    return f"{round((x or 0) * 100)}%"


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set[str]:
    """Numeric tokens, normalized: commas removed, trailing '.0' dropped."""
    out = set()
    for tok in _NUM.findall(text or ""):
        tok = tok.replace(",", "").rstrip(".")
        if "." in tok:
            tok = tok.rstrip("0").rstrip(".")
        out.add(tok)
    return out


def ungrounded_numbers(text: str, allowed: set[str]) -> set[str]:
    return {n for n in numbers_in(text) if n not in allowed and n not in FREE_NUMBERS}


def salary_fact(comp: CompensationAnalysis) -> Fact:
    d, cur = comp.disclosed, comp.currency
    stated = f"{comp.disclosed_any} of {comp.total_postings} relevant postings ({pct(comp.disclosure_rate)}) state a salary"
    caveat = "; ".join(comp.exclusion_notes) or None
    if d.count == 0:
        text = f"{stated}; none could be used, so no pay figure is given." if comp.disclosed_any else \
            f"None of the {comp.total_postings} relevant postings state a salary, so no pay figure is given."
    elif d.count == 1:
        text = f"{stated}; the only usable one is {money(d.median, cur)} a year."
    elif d.count < 5:
        text = (f"{stated}. The {d.count} usable salaries range from {money(d.min, cur)} to {money(d.max, cur)} "
                f"a year (median {money(d.median, cur)}); too few for a percentile range.")
    else:
        text = (f"{stated}. Across {d.count} usable salaries the median is {money(d.median, cur)} a year; "
                f"the middle half runs {money(d.p25, cur)} to {money(d.p75, cur)}.")
    return Fact("pay_disclosed", "compensation", text, comp.confidence.level, d.count, d.posting_ids[:10], caveat)


def build_facts(
    plan: SearchPlan,
    postings: list[Posting],
    retrieved: int,
    demand: DemandAnalysis,
    comp: CompensationAnalysis,
    skills: SkillAnalysis,
    outlook: OutlookDecision,
) -> list[Fact]:
    ids = [p.posting_id for p in postings]
    by_company: dict[str, list[str]] = {}
    for p in postings:
        by_company.setdefault(p.company or "Unknown employer", []).append(p.posting_id)
    where = plan.city if plan.location_scope == "city" else (plan.region or plan.city)
    facts: list[Fact] = []

    volume = (f"The jobs API reported {demand.api_reported_total} postings matching '{plan.role}' in {where} "
              f"over the last {demand.api_total_window_days or demand.window_days} days. " if demand.api_reported_total is not None else "")
    facts.append(Fact(
        "demand_volume", "demand",
        volume + f"Of {retrieved} postings retrieved, {demand.relevant_postings} were judged relevant to the role.",
        demand.confidence.level, demand.relevant_postings, ids[:10],
        caveat=None if demand.relevant_postings >= plan.min_relevant_postings else
        f"Below the planned minimum of {plan.min_relevant_postings} relevant postings.",
    ))
    if demand.top_employers:
        top = ", ".join(f"{e.company} ({e.postings})" for e in demand.top_employers[:3])
        facts.append(Fact(
            "demand_employers", "demand",
            f"{demand.unique_employers} different employers are hiring; the top 5 account for "
            f"{pct(demand.top_employer_share)} of relevant postings. Most active: {top}.",
            demand.confidence.level, demand.relevant_postings,
            [pid for e in demand.top_employers[:3] for pid in by_company.get(e.company, [])][:10],
        ))
    dated = demand.relevant_postings - demand.unknown_dates
    if dated:
        facts.append(Fact(
            "demand_recency", "demand",
            f"{demand.postings_last_7_days} of {dated} dated postings appeared in the last 7 days "
            f"(median age {demand.median_age_days:g} days).",
            demand.confidence.level, dated, [],
            caveat="Results arrive newest first, so the sample leans recent.",
        ))
    known = {k: v for k, v in demand.seniority_distribution.items() if k != "any"}
    if sum(known.values()) >= 5:
        mix = ", ".join(f"{k} {v}" for k, v in sorted(known.items(), key=lambda kv: -kv[1]))
        facts.append(Fact(
            "demand_seniority", "demand",
            f"{sum(known.values())} postings state a level: {mix}.",
            demand.confidence.level, sum(known.values()), [],
        ))

    facts.append(salary_fact(comp))
    if comp.predicted.count:
        p = comp.predicted
        facts.append(Fact(
            "pay_predicted", "compensation",
            f"The jobs API estimates pay for {p.count} further postings (median {money(p.median, comp.currency)} a year). "
            "These are the API's predictions, not employer figures.",
            Confidence.LOW, p.count, p.posting_ids[:10],
        ))

    if skills.top_skills:
        listed = ", ".join(f"{s.skill} ({s.postings}, {pct(s.share)})" for s in skills.top_skills[:6])
        facts.append(Fact(
            "skills_top", "skills",
            f"Most requested tools and skills, by number of postings mentioning them: {listed}. "
            f"{skills.postings_with_skills} of {skills.postings_analysed} postings named at least one.",
            skills.confidence.level, skills.postings_with_skills,
            [pid for s in skills.top_skills[:3] for pid in s.example_posting_ids][:10],
            caveat="Descriptions are short snippets, so these counts are lower bounds.",
        ))
    else:
        facts.append(Fact("skills_top", "skills", "No specific skills could be extracted from the postings.",
                          Confidence.LOW, 0, []))
    if skills.top_domain_knowledge:
        listed = ", ".join(f"{s.skill} ({s.postings})" for s in skills.top_domain_knowledge[:4])
        facts.append(Fact("skills_domain", "skills", f"Domain knowledge asked for: {listed}.",
                          skills.confidence.level, sum(s.postings for s in skills.top_domain_knowledge[:4]), []))

    scored = [s for s in outlook.signals if s.points]
    drivers = "; ".join(f"{s.name.lower()}: {s.value} ({s.points:+d})" for s in scored) or "no signal moved the score"
    facts.append(Fact(
        "outlook", "outlook",
        f"Outlook is {outlook.label.value} (score {outlook.score:g} on a scale where 4 means Hard to fill). Drivers: {drivers}.",
        outlook.confidence.level, outlook.confidence.supporting_postings, [],
        caveat="Measures employer demand from postings, not how many candidates exist.",
    ))
    return facts


def allowed_numbers(facts: list[Fact], extra: list[str]) -> set[str]:
    out: set[str] = set()
    for f in facts:
        out |= numbers_in(f.text) | numbers_in(f.caveat or "")
    for e in extra:
        out |= numbers_in(e)
    return out


def salary_band_values(stats: SalaryStats) -> tuple[float | None, float | None]:
    if stats.count >= 5:
        return stats.p25, stats.p75
    if stats.count:
        return stats.min, stats.max
    return None, None

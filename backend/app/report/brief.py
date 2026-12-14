"""Assemble the MarketBrief from computed analysis plus a validated narrative.

The LLM narrative is checked field by field. Any sentence that states a number not present in the
facts, names a different outlook label, or claims something about candidate supply is replaced by
the template wording for that field. So a bad LLM answer degrades the prose, never the numbers.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from app.report.facts import Fact, allowed_numbers, money, salary_band_values, ungrounded_numbers
from app.schemas import (
    BriefNarrative,
    CompensationAnalysis,
    DemandAnalysis,
    EvidenceRef,
    HiringOutlook,
    Insight,
    MarketBrief,
    OutlookDecision,
    OutlookLabel,
    Posting,
    Recommendations,
    RunNotes,
    SalaryBand,
    SkillAnalysis,
)

SUPPLY_CLAIMS = re.compile(r"\b(shortage|scarcit|scarce|surplus|oversuppl|undersuppl|talent pool is|few candidates|many candidates|plenty of candidates)", re.I)
MAX_SUMMARY_SENTENCES = 4


def sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s])


def text_problem(text: str, allowed: set[str], label: OutlookLabel | None = None) -> str | None:
    """Why ``text`` is unacceptable, or None."""
    if not text or not text.strip():
        return "empty"
    bad = ungrounded_numbers(text, allowed)
    if bad:
        return f"numbers not in the facts: {', '.join(sorted(bad))}"
    if SUPPLY_CLAIMS.search(text):
        return "claims something about candidate supply"
    if label is not None:
        others = [lb.value for lb in OutlookLabel if lb != label and lb.value.lower() in text.lower()]
        if others:
            return f"names a different outlook label ({others[0]})"
    return None


# ---- templates (used when the LLM is unavailable or its text is rejected) ---------------------

def template_summary(role: str, where: str, demand: DemandAnalysis, comp: CompensationAnalysis, outlook: OutlookDecision) -> str:
    d = comp.disclosed
    pay = (f"the median disclosed salary is {money(d.median, comp.currency)} a year across {d.count} postings"
           if d.count >= 2 else "too few postings disclose pay to give a reliable figure")
    return (f"We found {demand.relevant_postings} relevant {role} postings in {where} from "
            f"{demand.unique_employers} employers. Of these, {pay}. "
            f"The hiring outlook is {outlook.label.value} ({outlook.confidence.level.value} confidence).")


def template_outlook_reason(outlook: OutlookDecision) -> str:
    drivers = [s.note.lower() for s in outlook.signals if s.points]
    if not drivers:
        return f"{outlook.label.value}: no demand signal stood out in either direction."
    return f"{outlook.label.value}: " + "; ".join(drivers) + "."


def template_notes(comp: CompensationAnalysis, skills: SkillAnalysis) -> list[str]:
    notes = []
    if skills.top_skills:
        notes.append("Lead the job ad with " + ", ".join(s.skill for s in skills.top_skills[:3]) + ".")
    if comp.disclosure_rate < 0.3:
        notes.append("Few local employers publish pay; stating a salary range could make the ad stand out.")
    return notes


# ---- validation -------------------------------------------------------------------------------

def validate_narrative(
    narrative: BriefNarrative | None, facts: list[Fact], allowed: set[str], label: OutlookLabel,
) -> tuple[dict, list[str]]:
    """Returns (accepted fields, problems). Accepted fields: summary, outlook_reason,
    findings {fact_id: text}, notes [str]. Missing keys mean 'use the template'."""
    if narrative is None:
        return {}, ["no narrative"]
    ok: dict = {"findings": {}, "notes": []}
    problems: list[str] = []
    fact_ids = {f.id for f in facts}

    problem = text_problem(narrative.summary, allowed, label)
    if problem is None and sentences(narrative.summary) > MAX_SUMMARY_SENTENCES:
        problem = f"summary has {sentences(narrative.summary)} sentences (max 3)"
    if problem:
        problems.append(f"summary: {problem}")
    else:
        ok["summary"] = narrative.summary.strip()

    problem = text_problem(narrative.outlook_reason, allowed, label)
    if problem:
        problems.append(f"outlook_reason: {problem}")
    else:
        ok["outlook_reason"] = " ".join(narrative.outlook_reason.split())

    for item in narrative.insights:
        if item.fact_id not in fact_ids:
            problems.append(f"insight for unknown fact_id '{item.fact_id}'")
            continue
        if item.fact_id in ok["findings"]:
            continue
        problem = text_problem(item.finding, allowed, label)
        if problem:
            problems.append(f"insight {item.fact_id}: {problem}")
        else:
            ok["findings"][item.fact_id] = item.finding.strip()

    for note in narrative.recommendation_notes[:3]:
        problem = text_problem(note, allowed, label)
        if problem:
            problems.append(f"recommendation note: {problem}")
        else:
            ok["notes"].append(note.strip())
    return ok, problems


# ---- assembly ---------------------------------------------------------------------------------

def salary_band(comp: CompensationAnalysis) -> SalaryBand:
    d = comp.disclosed
    low, high = salary_band_values(d)
    if d.count >= 5:
        basis = f"Employer-disclosed salaries, 25th to 75th percentile, n={d.count}"
    elif d.count >= 2:
        basis = f"Range of only {d.count} employer-disclosed salaries; indicative, not a benchmark"
    elif d.count == 1:
        basis = "A single employer-disclosed salary; indicative only"
    else:
        basis = "No usable employer-disclosed salaries; no band given"
    return SalaryBand(currency=comp.currency, low=low, high=high, basis=basis, confidence=comp.confidence.level)


def limitations(*, plan, demand, comp, skills, sufficient, retries_used, providers) -> list[str]:
    out = ["Job postings measure employer demand. They say nothing direct about how many candidates are available."]
    if "adzuna" in providers:
        out.append("Adzuna returns 500-character description snippets, so skill counts are lower bounds.")
    if demand.api_reported_total and demand.api_reported_total > demand.relevant_postings:
        out.append("Results are sorted newest first, so the sample is the most recent part of the market.")
    if comp.disclosure_rate < 0.3:
        out.append(f"Only {comp.disclosed_any} of {comp.total_postings} postings state pay; the salary figures rest on few data points.")
    if comp.excluded_count:
        out.append(f"{comp.excluded_count} stated salaries were excluded (hourly, other currency or implausible); see compensation notes.")
    if not sufficient:
        out.append(f"Only {demand.relevant_postings} relevant postings, below the minimum of {plan.min_relevant_postings}; "
                   "every confidence level was lowered one step.")
    if retries_used:
        out.append(f"The search was broadened {retries_used} time(s) (maximum 2) before analysis.")
    if skills.failed_posting_ids:
        out.append(f"Skill extraction failed for {len(skills.failed_posting_ids)} posting(s); they are left out of skill counts.")
    return out


def assemble_brief(
    *,
    state: dict,
    postings: list[Posting],
    facts: list[Fact],
    accepted: dict,
    problems: list[str],
    llm_used: bool,
) -> MarketBrief:
    plan = state["plan"]
    demand, comp, skills, outlook = state["demand"], state["compensation"], state["skills"], state["outlook"]
    where = plan.city if plan.location_scope == "city" else (plan.region or plan.city)
    findings = accepted.get("findings", {})

    insights = [
        Insight(fact_id=f.id, dimension=f.dimension, finding=findings.get(f.id, f.text), confidence=f.confidence,
                supporting_postings=f.supporting_postings, evidence=f.evidence, caveat=f.caveat)
        for f in facts
    ]
    notes = accepted.get("notes") or template_notes(comp, skills)
    if comp.disclosed.count < 5:
        notes = notes + [f"Treat the salary band as indicative: it rests on {comp.disclosed.count} disclosed salaries."]
    titles = list(demand.title_distribution)
    if titles and titles[0] != plan.role.lower():
        notes.append(f"The most common posting title was '{titles[0]}'.")

    attempts = state.get("search_attempts") or []
    providers = {c.provider for a in attempts for c in a.tool_calls if c.provider}
    sources = {"adzuna": "Adzuna (https://www.adzuna.in)", "jooble": "Jooble (https://jooble.org)"}
    retries = state.get("search_round", 0)
    sufficient = state.get("sample_sufficient", False)
    assumptions = list(dict.fromkeys((state.get("assumptions") or []) + plan.assumptions))

    evidence_ids = list(dict.fromkeys(pid for i in insights for pid in i.evidence))
    by_id = {p.posting_id: p for p in postings}
    evidence = [EvidenceRef(posting_id=pid, title=by_id[pid].title, company=by_id[pid].company, url=by_id[pid].url)
                for pid in evidence_ids if pid in by_id]

    llm_fields = sum(1 for k in ("summary", "outlook_reason") if k in accepted) + len(findings)
    source = "template" if not llm_used or llm_fields == 0 else ("mixed" if problems else "llm")
    errors = list(state.get("errors") or [])
    if llm_used and problems:
        errors.append(f"Brief: {len(problems)} LLM text item(s) rejected and replaced by template wording "
                      f"({'; '.join(problems[:3])})")

    return MarketBrief(
        generated_at=datetime.now(UTC),
        thread_id=state.get("thread_id") or "",
        request=state["request"],
        plan=plan,
        summary=accepted.get("summary") or template_summary(plan.role, where, demand, comp, outlook),
        insights=insights,
        recommendations=Recommendations(
            job_title=plan.role,
            salary_band=salary_band(comp),
            lead_skills=[s.skill for s in skills.top_skills[:6]],
            notes=notes[:5],
        ),
        hiring_outlook=HiringOutlook(
            label=outlook.label,
            reason=accepted.get("outlook_reason") or template_outlook_reason(outlook),
            confidence=outlook.confidence.level,
        ),
        demand=demand,
        compensation=comp,
        skills=skills,
        outlook_decision=outlook,
        run_notes=RunNotes(
            clarifications=state.get("clarifications") or [],
            plan_review=state.get("plan_review_note"),
            search_history=attempts,
            postings_retrieved=len(state.get("postings") or {}),
            postings_analysed=len(postings),
            retries_used=retries,
            sample_sufficient=sufficient,
            assumptions=assumptions,
            limitations=limitations(plan=plan, demand=demand, comp=comp, skills=skills, sufficient=sufficient,
                                    retries_used=retries, providers=providers),
            errors=errors,
        ),
        evidence=evidence,
        narrative_source=source,
        data_source="Jobs data by " + " and ".join(sources[p] for p in sorted(providers) if p in sources)
        if providers else "No jobs API was reached",
    )


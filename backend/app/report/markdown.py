"""Render a MarketBrief to Markdown. Reads only the brief object, so JSON and Markdown agree."""

from __future__ import annotations

from app.report.facts import money, pct
from app.schemas import MarketBrief


def _cell(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def render_markdown(b: MarketBrief) -> str:
    plan, rec, out, notes = b.plan, b.recommendations, b.hiring_outlook, b.run_notes
    where = plan.city if plan.location_scope == "city" else (plan.region or plan.city)
    cur = b.compensation.currency
    lines: list[str] = [
        f"# Talent market brief: {plan.role}, {where}",
        "",
        f"_Generated {b.generated_at:%Y-%m-%d %H:%M} UTC · {notes.postings_analysed} relevant postings analysed · "
        f"{b.data_source}_",
        "",
        "## Summary",
        "",
        b.summary,
        "",
        "## Insights",
        "",
        "| Area | Finding | Confidence | Postings |",
        "|---|---|---|---|",
    ]
    for i in b.insights:
        finding = i.finding + (f" _({i.caveat})_" if i.caveat else "")
        lines.append(f"| {i.dimension.capitalize()} | {_cell(finding)} | {i.confidence.value} | {i.supporting_postings} |")

    band = rec.salary_band
    band_text = (f"{money(band.low, cur)} to {money(band.high, cur)} a year" if band.low is not None and band.low != band.high
                 else f"{money(band.low, cur)} a year" if band.low is not None else "Not enough data")
    lines += [
        "",
        "## Recommendations",
        "",
        f"- **Job title:** {rec.job_title}",
        f"- **Salary band:** {band_text} ({band.basis}; {band.confidence.value} confidence)",
        f"- **Lead skills:** {', '.join(rec.lead_skills) if rec.lead_skills else 'None identified'}",
    ]
    lines += [f"- {n}" for n in rec.notes]

    lines += [
        "",
        "## Hiring outlook",
        "",
        f"**{out.label.value}** ({out.confidence.value} confidence). {out.reason}",
        "",
        "| Signal | Value | Points | Note |",
        "|---|---|---|---|",
    ]
    for s in b.outlook_decision.signals:
        lines.append(f"| {s.name} | {_cell(s.value)} | {s.points:+d} | {_cell(s.note)} |")
    lines += ["", f"Score {b.outlook_decision.score:g}: 0 or less is Favourable, 1 to 3 Competitive, 4 Hard to fill. "
              "This measures employer demand, not candidate supply."]

    d, c = b.demand, b.compensation
    lines += [
        "",
        "## Details",
        "",
        "### Demand",
        "",
        f"- Relevant postings: {d.relevant_postings} (API reported {d.api_reported_total if d.api_reported_total is not None else 'n/a'} "
        f"matches for the core search over {d.api_total_window_days or d.window_days} days); repeat sightings removed: {d.duplicates_removed}",
        f"- Employers: {d.unique_employers}; top 5 share {pct(d.top_employer_share)}",
        f"- Posted in the last 7 days: {d.postings_last_7_days}; median age {d.median_age_days if d.median_age_days is not None else 'n/a'} days",
    ]
    if d.top_employers:
        lines.append("- Top employers: " + ", ".join(f"{e.company} ({e.postings})" for e in d.top_employers[:8]))
    lines += [
        "",
        "### Compensation",
        "",
        f"- Postings stating pay: {c.disclosed_any} of {c.total_postings} ({pct(c.disclosure_rate)})",
        f"- Usable disclosed salaries: {c.disclosed.count}" + (
            (f"; median {money(c.disclosed.median, cur)}, P25 {money(c.disclosed.p25, cur)}, P75 {money(c.disclosed.p75, cur)}"
             if c.disclosed.count >= 5 else
             f"; median {money(c.disclosed.median, cur)}, range {money(c.disclosed.min, cur)} to {money(c.disclosed.max, cur)}")
            if c.disclosed.count else ""),
        f"- API-predicted salaries (kept separate): {c.predicted.count}" + (
            f"; median {money(c.predicted.median, cur)}" if c.predicted.count else ""),
    ]
    lines += [f"- Excluded: {n}" for n in c.exclusion_notes]
    lines += ["", "### Skills", "", f"Counted once per posting; {b.skills.postings_with_skills} of "
              f"{b.skills.postings_analysed} postings named at least one skill.", ""]
    if b.skills.top_skills:
        lines += ["| Skill | Postings | Share | Variants seen |", "|---|---|---|---|"]
        lines += [f"| {s.skill} | {s.postings} | {pct(s.share)} | {_cell(', '.join(s.variants_seen))} |" for s in b.skills.top_skills]
    if b.skills.top_domain_knowledge:
        lines += ["", "Domain knowledge: " + ", ".join(f"{s.skill} ({s.postings})" for s in b.skills.top_domain_knowledge)]

    lines += ["", "## Run notes", ""]
    if notes.clarifications:
        lines += ["**Clarifying questions**", ""]
        for ex in notes.clarifications:
            for q in ex.questions:
                lines.append(f"- Q: {q.question} A: {ex.answers.get(q.id, '(no answer)')}")
        lines += ["", "**Search**", ""]
    else:
        lines += ["- No clarifying questions were needed."]
    if notes.plan_review:
        lines += [f"- Plan review: {notes.plan_review}"]
    lines += [
        f"- Postings retrieved: {notes.postings_retrieved}; analysed: {notes.postings_analysed}; "
        f"search broadened {notes.retries_used} time(s); sample {'sufficient' if notes.sample_sufficient else 'below the minimum'}",
        f"- Search titles: {', '.join(plan.title_variants)}",
    ]
    for a in notes.search_history:
        calls = ", ".join(f"'{t.query}' p{t.page}" + (" (cached)" if t.cached else "") + (f" [error: {t.error}]" if t.error else "")
                          for t in a.tool_calls)
        lines.append(f"- Round {a.round} ({a.max_days_old} days): {calls or 'no calls'}; "
                     f"{a.new_unique_postings} new postings, {a.relevant_after_round if a.relevant_after_round is not None else '?'} relevant so far")
    if notes.assumptions:
        lines += ["", "**Assumptions**", ""] + [f"- {a}" for a in notes.assumptions]
    lines += ["", "**Limitations**", ""] + [f"- {x}" for x in notes.limitations]
    if notes.errors:
        lines += ["", "**Problems during the run**", ""] + [f"- {e}" for e in notes.errors]

    if b.evidence:
        lines += ["", "## Evidence", ""]
        for e in b.evidence:
            name = f"{e.title}" + (f", {e.company}" if e.company else "")
            lines.append(f"- `{e.posting_id}` [{_cell(name)}]({e.url})" if e.url else f"- `{e.posting_id}` {name}")
    lines += ["", f"_Prose: {b.narrative_source}. All numbers are computed in Python from the postings listed._", ""]
    return "\n".join(lines)

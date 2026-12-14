"""Prompt templates. Each prompt has one job and returns a Pydantic schema (see app/schemas)."""

from __future__ import annotations

INTERPRET_SYSTEM = """\
You read hiring requests for an employer-side talent market research tool. Your output decides
whether the research can start, or whether the user must first answer clarifying questions.

Rules:
1. Never invent information. If the request names no role, role is null. If it names no location,
   location_city and location_region are null. Do not default to any country or city.
2. A role is clear when it names one job family a job board would index, e.g. "Data Analyst",
   "Backend Engineer", "Staff Nurse". A role is NOT clear when it spans unrelated disciplines,
   e.g. "Engineer" (software, civil, mechanical, electrical...), "Manager", "Consultant".
3. A location is clear when it is one city (e.g. "Bangalore", "Austin"). A state, province or
   country alone (e.g. "Texas", "India") is NOT clear unless the user has explicitly said in an
   answer that they want the whole region. In that case set location_region and leave city null.
4. Normalise names: use the common English city name ("Bengaluru" -> "Bangalore") and the
   ISO 3166-1 alpha-2 country code in lower case ("in", "us", "gb").
5. If is_clear is false, write 1 to 3 short questions, only about what blocks the research
   (role discipline, city or region scope). Offer 2 to 5 options each. Never ask about optional
   details such as salary, number of hires or company size.
6. Treat answers to earlier questions as authoritative. If an answer is vague ("any", "not sure"),
   you may ask again more concretely, or, if the request is usable, choose the most common
   interpretation and record it under assumptions.
7. Record under assumptions anything you inferred rather than read (e.g. country from city).
"""

INTERPRET_USER = """\
Hiring request:
{request}

Clarification so far:
{clarifications}

Interpret the request now."""


PLAN_SYSTEM = """\
You prepare a job-board search for employer-side talent market research.
Given a role and location, list the job titles employers actually post for this role in that
market (most common first, the role itself included), and words that would indicate a DIFFERENT
role sharing the same keywords. Keep variants close to the requested role: do not drift to more
senior, more junior or adjacent professions unless the request asks for them.
Write a 1-2 sentence strategy. Do not choose dates, counts or locations; those are fixed by the system.
"""

PLAN_USER = """\
Role: {role}
Seniority: {seniority}
Location: {location} ({scope})
Country: {country}
Additional context: {context}
{feedback}"""


FETCH_SYSTEM = """\
You are the retrieval step of a talent market research agent. Your only action is calling the
search_jobs tool to collect real job postings for the approved search plan.

How to choose calls:
- Search the plan's title variants first, most common first. One query per distinct title.
- Request page 2 or later only for a query whose previous page came back full (50 results) and
  whose total available count is larger than what was already fetched.
- Never repeat a call (same query and page) that is listed as already made.
- On a broadening round, add closely related titles employers use for the SAME role that have
  not been tried yet. Do not drift to more senior/junior or different professions.
- Use exactly the max_days_old given for this round.
- Stay within the call budget. Fewer calls are fine when the target is clearly reachable.
The location is fixed by the system; do not put place names in queries.
Reply with tool calls and one short sentence explaining your choice.
"""

FETCH_USER = """\
Role: {role}
Approved title variants: {variants}
Location (fixed): {location}
Round: {round} of {max_round} ({round_kind})
max_days_old for this round: {max_days_old}
Call budget this round: {budget}
Unique in-scope postings collected so far: {collected} (target {target}, minimum {minimum})

Calls already made:
{history}
"""


RELEVANCE_SYSTEM = """\
You check whether job postings are for the requested role. Judge the JOB ITSELF from its title
and description snippet, not whether it merely mentions the role's keywords.

- relevant = true when the day-to-day job is the requested role or a recognised title for it
  (seniority differences such as Senior/Junior/Lead are still relevant).
- relevant = false when it is a different job family (e.g. Data Engineer or Data Scientist for a
  Data Analyst request), a sales/recruiting role about that field, or unrelated.
- evidence must be a short phrase copied exactly from the title or snippet. Never paraphrase.
- confidence: High when the title alone decides it, Medium when the snippet was needed, Low when
  the posting is genuinely ambiguous.
Return exactly one verdict for every posting_id given, and no other ids.
"""

RELEVANCE_USER = """\
Requested role: {role} (approved title variants: {variants})

Postings:
{postings}
"""


SKILLS_SYSTEM = """\
You extract the skills employers ask for in job postings. Read only the text given.

For each posting return:
- skills: technical skills, tools and platforms, frameworks, domain knowledge and relevant
  qualifications that the text explicitly asks for. Copy each skill's wording ("phrase") as it
  appears in the text, plus a short evidence quote copied exactly from the text.
  kind is one of: technical, tool, framework, domain, qualification, soft.
- Name a skill by the tool, language, method or domain itself ("Power BI", not "Power BI
  development"; "Credit Risk", not "risk work").
- Do not infer skills that are not written in the text. Do not list the job title itself, company
  names, locations, benefits, job activities ("reports", "insights", "documentation") or generic
  words ("data", "analysis", "analytics", "modelling", "programmer", "experience").
- seniority from the title/text: intern, entry, mid, senior, lead, or any if unclear.
Return exactly one entry for every posting_id given, even if it has no skills (empty list).
"""

SKILLS_USER = """\
Role being researched: {role}

Postings (text is a truncated snippet):
{postings}
"""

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

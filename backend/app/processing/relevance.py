"""Deterministic relevance rules. The LLM only sees postings these rules cannot decide.

Live check (Data Analyst, Bangalore, title_only search): most titles contain the role phrase
("Senior Data Analyst", "Data Analyst II"); a minority reorder the words ("Analyst, Data
Management") or blend roles ("Technical Business Analyst - Data & Digital"). Rules settle the
first group for free; the rest go to the LLM.
"""

from __future__ import annotations

import re

from app.processing.text import normalize_title
from app.schemas import Confidence, Posting, RelevanceVerdict, SearchPlan

# Head nouns that name a different job family. If the requested role's head noun is absent and
# one of these is present, the posting is a different role (e.g. "Data Engineer" for "Data Analyst").
ROLE_HEAD_NOUNS = {
    "analyst", "engineer", "developer", "scientist", "manager", "architect", "designer", "consultant",
    "administrator", "specialist", "accountant", "executive", "officer", "director", "lead", "associate",
    "technician", "nurse", "teacher", "recruiter", "writer", "tester", "intern", "programmer", "owner",
}
STOP = {"of", "and", "the", "for", "in", "a", "an", "to", "with", "sr", "jr", "senior", "junior", "lead", "ii", "iii", "i"}


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9+#]+", normalize_title(text)) if t and t not in STOP]


def _excluded_in(term: str, title_norm: str) -> bool:
    """Whole-word match that keeps seniority words: STOP drops 'senior' and 'lead' for role
    matching, which would make an approved exclusion like 'Senior' silently never apply."""
    words = lambda t: [w for w in re.split(r"[^a-z0-9+#]+", normalize_title(t)) if w]  # noqa: E731
    p = " ".join(words(term))
    return bool(p) and f" {p} " in f" {' '.join(words(title_norm))} "


def _phrase_in(phrase: str, title_norm: str) -> bool:
    p = " ".join(_tokens(phrase))
    return bool(p) and f" {p} " in f" {' '.join(_tokens(title_norm))} "


def rule_verdict(posting: Posting, plan: SearchPlan) -> RelevanceVerdict | None:
    """Return a verdict when the title decides it, or None when the LLM should judge."""
    title = posting.normalized_title
    title_tokens = set(_tokens(title))

    for term in plan.exclude_terms:
        if term and _excluded_in(term, title):
            return RelevanceVerdict(
                posting_id=posting.posting_id, relevant=False, matched_role=None,
                reason=f"Title contains excluded term '{term}'", confidence=Confidence.HIGH,
                evidence=posting.title, method="rule",
            )

    for variant in [plan.role, *plan.title_variants]:
        if _phrase_in(variant, title):
            return RelevanceVerdict(
                posting_id=posting.posting_id, relevant=True, matched_role=variant,
                reason=f"Title contains '{variant}'", confidence=Confidence.HIGH,
                evidence=posting.title, method="rule",
            )

    role_tokens = _tokens(plan.role)
    head = role_tokens[-1] if role_tokens else ""
    other_heads = (title_tokens & ROLE_HEAD_NOUNS) - {head}
    if head and head not in title_tokens and other_heads:
        return RelevanceVerdict(
            posting_id=posting.posting_id, relevant=False, matched_role=None,
            reason=f"Title names a different role ('{sorted(other_heads)[0]}', not '{head}')",
            confidence=Confidence.MEDIUM, evidence=posting.title, method="rule",
        )
    return None


def fallback_verdict(posting: Posting, plan: SearchPlan) -> RelevanceVerdict:
    """Used when the LLM is unavailable: relevant only if every role word appears in the title."""
    role_tokens = set(_tokens(plan.role))
    hit = bool(role_tokens) and role_tokens <= set(_tokens(posting.normalized_title))
    return RelevanceVerdict(
        posting_id=posting.posting_id, relevant=hit, matched_role=plan.role if hit else None,
        reason="All role words in title (LLM unavailable)" if hit else "Role words missing from title (LLM unavailable)",
        confidence=Confidence.LOW, evidence=posting.title, method="rule-fallback",
    )


def evidence_is_grounded(evidence: str | None, posting: Posting) -> bool:
    """True if the quoted evidence actually appears in the posting's title or description."""
    if not evidence:
        return False
    norm = lambda s: re.sub(r"\s+", " ", s.lower()).strip()  # noqa: E731
    return norm(evidence).strip(" .\"'") in norm(f"{posting.title} {posting.description}")

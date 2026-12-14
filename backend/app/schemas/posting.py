"""Job postings: raw source record, normalized form, and per-posting LLM judgements."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import Confidence, SalaryPeriod, Seniority


class SalaryInfo(BaseModel):
    """Salary as the source gave it, plus an INR/year figure only where conversion is defensible."""

    raw_text: str | None = Field(None, description="Salary exactly as written, when the source gives text (e.g. Jooble)")
    raw_min: float | None = None
    raw_max: float | None = None
    currency: str | None = None
    period: SalaryPeriod = SalaryPeriod.UNKNOWN
    is_predicted: bool = False
    annual_min: float | None = None
    annual_max: float | None = None
    annual_mid: float | None = None
    usable: bool = False
    note: str | None = Field(None, description="Why a value was excluded or how it was converted")


class Posting(BaseModel):
    """A normalized posting. ``posting_id`` is our stable internal ID; ``source_id`` is Adzuna's."""

    posting_id: str
    source: str = "adzuna"
    source_id: str
    url: str | None = None
    title: str
    normalized_title: str
    company: str | None = None
    normalized_company: str | None = None
    location: str | None = None
    location_area: list[str] = Field(default_factory=list)
    created_at: datetime | None = None
    description: str = ""
    contract_time: str | None = None
    contract_type: str | None = None
    category: str | None = None
    salary: SalaryInfo = Field(default_factory=SalaryInfo)
    found_by_query: str | None = None
    fetch_round: int = 0
    raw: dict[str, Any] = Field(default_factory=dict, description="Original API record, preserved for provenance")


class RelevanceVerdict(BaseModel):
    posting_id: str
    relevant: bool
    matched_role: str | None = None
    reason: str
    confidence: Confidence
    evidence: str | None = Field(None, description="Short quote from the title/description supporting the verdict")
    method: str = Field("llm", description="'rule' or 'llm'")


class RelevanceBatchResult(BaseModel):
    """Structured LLM output for one relevance batch."""

    verdicts: list[RelevanceVerdict]


class ExtractedSkill(BaseModel):
    phrase: str = Field(..., description="The skill exactly as written in the posting")
    kind: str = Field("technical", description="technical | tool | framework | domain | qualification | soft")
    evidence: str | None = Field(None, description="Short quote containing the skill")


class PostingSkills(BaseModel):
    posting_id: str
    seniority: Seniority = Seniority.ANY
    skills: list[ExtractedSkill] = Field(default_factory=list)


class SkillBatchResult(BaseModel):
    """Structured LLM output for one skill-extraction batch."""

    postings: list[PostingSkills]


class SkillMention(BaseModel):
    """A validated skill on one posting (Python-built from the LLM's ExtractedSkill)."""

    canonical: str
    phrase: str
    kind: str = "technical"
    known: bool = Field(..., description="True if the canonical name came from the curated taxonomy")
    evidence: str | None = None


class PostingSkillSet(BaseModel):
    """Validated extraction result for one posting; each canonical skill appears at most once."""

    posting_id: str
    seniority: Seniority = Seniority.ANY
    skills: list[SkillMention] = Field(default_factory=list)
    dropped_phrases: list[str] = Field(default_factory=list, description="Skills the model named but the text does not mention")

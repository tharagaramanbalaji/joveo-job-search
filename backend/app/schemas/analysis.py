"""Python-computed analysis results. No field here is ever filled by an LLM."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.common import Confidence, OutlookLabel


class ConfidenceAssessment(BaseModel):
    level: Confidence
    supporting_postings: int
    rationale: str


class EmployerCount(BaseModel):
    company: str
    postings: int
    share: float


class DemandAnalysis(BaseModel):
    window_days: int = Field(..., description="Date window of the last search round")
    api_reported_total: int | None = Field(None, description="Matches the jobs API reported for the core title (before relevance filtering)")
    api_total_window_days: int | None = Field(None, description="Date window of the search that produced api_reported_total (the first round)")
    relevant_postings: int
    unique_employers: int
    unique_records: int
    duplicates_removed: int
    postings_last_7_days: int
    postings_last_30_days: int
    unknown_dates: int = 0
    median_age_days: float | None = None
    top_employers: list[EmployerCount] = Field(default_factory=list)
    top_employer_share: float | None = Field(None, description="Share of postings from the top 5 employers")
    title_distribution: dict[str, int] = Field(default_factory=dict)
    seniority_distribution: dict[str, int] = Field(default_factory=dict)
    confidence: ConfidenceAssessment


class SalaryStats(BaseModel):
    count: int
    median: float | None = None
    p25: float | None = None
    p75: float | None = None
    min: float | None = None
    max: float | None = None
    posting_ids: list[str] = Field(default_factory=list)


class CompensationAnalysis(BaseModel):
    currency: str
    period: str = "year"
    total_postings: int
    disclosed_any: int = Field(0, description="Postings where the employer states any pay (usable or not)")
    disclosed: SalaryStats
    predicted: SalaryStats
    disclosure_rate: float = Field(..., description="disclosed_any / total_postings")
    excluded_count: int = 0
    exclusion_notes: list[str] = Field(default_factory=list)
    confidence: ConfidenceAssessment


class SkillStat(BaseModel):
    skill: str
    kind: str = "technical"
    postings: int
    share: float
    variants_seen: list[str] = Field(default_factory=list)
    example_posting_ids: list[str] = Field(default_factory=list, max_length=5)


class SkillAnalysis(BaseModel):
    postings_analysed: int
    postings_with_skills: int
    top_skills: list[SkillStat] = Field(default_factory=list)
    top_domain_knowledge: list[SkillStat] = Field(default_factory=list)
    failed_posting_ids: list[str] = Field(default_factory=list)
    confidence: ConfidenceAssessment


class OutlookSignal(BaseModel):
    name: str
    value: str
    points: int = Field(0, description="Contribution to the outlook score: -1 easier ... +2 harder")
    note: str = ""


class OutlookDecision(BaseModel):
    """Output of the rules engine. The LLM may explain it but cannot change ``label``."""

    label: OutlookLabel
    score: float
    signals: list[OutlookSignal] = Field(default_factory=list)
    confidence: ConfidenceAssessment

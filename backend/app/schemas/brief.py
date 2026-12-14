"""The final market brief. Section names mirror the assignment (Step 5).

``BriefNarrative`` is the only LLM-written part: prose that references facts by ID.
``MarketBrief`` is assembled in Python from computed analysis + the narrative, then rendered
to both JSON and Markdown, so the two outputs cannot disagree.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.analysis import (
    CompensationAnalysis,
    DemandAnalysis,
    OutlookDecision,
    SkillAnalysis,
)
from app.schemas.common import Confidence, OutlookLabel
from app.schemas.plan import SearchAttempt, SearchPlan
from app.schemas.request import ClarificationExchange, HiringRequest


class EvidenceRef(BaseModel):
    posting_id: str
    title: str
    company: str | None = None
    url: str | None = None


class Insight(BaseModel):
    fact_id: str = Field(..., description="ID of the Python-computed fact this insight states")
    dimension: str = Field(..., description="demand | compensation | skills | outlook")
    finding: str
    confidence: Confidence
    supporting_postings: int = Field(..., ge=0)
    evidence: list[str] = Field(default_factory=list, description="posting_ids backing this insight")
    caveat: str | None = None


class SalaryBand(BaseModel):
    currency: str
    period: str = "year"
    low: float | None = None
    high: float | None = None
    basis: str = Field(..., description="e.g. 'Disclosed salaries, 25th-75th percentile, n=14'")
    confidence: Confidence


class Recommendations(BaseModel):
    job_title: str
    salary_band: SalaryBand
    lead_skills: list[str] = Field(default_factory=list, max_length=8)
    notes: list[str] = Field(default_factory=list)


class HiringOutlook(BaseModel):
    label: OutlookLabel
    reason: str = Field(..., description="One line")
    confidence: Confidence

    @field_validator("reason")
    @classmethod
    def _one_line(cls, v: str) -> str:
        return " ".join(v.split())


class RunNotes(BaseModel):
    clarifications: list[ClarificationExchange] = Field(default_factory=list)
    plan_review: str | None = None
    search_history: list[SearchAttempt] = Field(default_factory=list)
    postings_retrieved: int = 0
    postings_analysed: int = 0
    retries_used: int = 0
    sample_sufficient: bool = False
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class NarrativeInsight(BaseModel):
    fact_id: str = Field(..., description="The fact this sentence restates, e.g. 'demand_volume'")
    finding: str = Field(..., description="One or two plain sentences for a recruiter; numbers copied exactly from the fact")


class BriefNarrative(BaseModel):
    """Structured LLM output for the brief-writing node. Prose only: it rewords Python-computed
    facts and may not introduce numbers, confidence levels or a different outlook label."""

    summary: str = Field(..., description="2-3 sentences")
    insights: list[NarrativeInsight] = Field(default_factory=list, max_length=12)
    outlook_reason: str = Field(..., description="One line explaining the rules-engine label")
    recommendation_notes: list[str] = Field(default_factory=list, max_length=4)


class MarketBrief(BaseModel):
    schema_version: str = "1.0"
    generated_at: datetime
    thread_id: str
    request: HiringRequest
    plan: SearchPlan
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    demand: DemandAnalysis
    compensation: CompensationAnalysis
    skills: SkillAnalysis
    outlook_decision: OutlookDecision
    run_notes: RunNotes
    evidence: list[EvidenceRef] = Field(default_factory=list)
    narrative_source: str = Field("llm", description="'llm', 'mixed' (some LLM text rejected) or 'template'")
    data_source: str = "Jobs data by Adzuna (https://www.adzuna.in)"

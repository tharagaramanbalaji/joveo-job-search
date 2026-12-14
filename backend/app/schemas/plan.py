"""Search plan (shown to the user for approval) and the per-round search history."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class SearchPlan(BaseModel):
    role: str
    title_variants: list[str] = Field(default_factory=list, max_length=8)
    city: str = Field(..., description="Location passed to the jobs API: a city, or a region when location_scope='region'")
    location_scope: Literal["city", "region"] = "city"
    region: str | None = None
    country_code: str = "in"
    max_days_old: int = Field(30, ge=1, le=365)
    target_postings: int = Field(50, ge=10, le=500)
    min_relevant_postings: int = Field(30, ge=1, le=500)
    max_retries: int = Field(2, ge=0, le=2)
    exclude_terms: list[str] = Field(default_factory=list, max_length=10)
    currency: str = "INR"
    assumptions: list[str] = Field(default_factory=list)
    strategy: str = Field("", description="Plain-language description of how the search will proceed")

    @field_validator("title_variants", "exclude_terms")
    @classmethod
    def _dedupe(cls, v: list[str]) -> list[str]:
        seen: set[str] = set()
        out = []
        for item in (s.strip() for s in v):
            if item and item.lower() not in seen:
                seen.add(item.lower())
                out.append(item)
        return out


class PlanDraft(BaseModel):
    """Structured LLM output for the plan node: only the parts that need language understanding.
    Dates, targets, retries, location and currency are set in Python from config and the request."""

    title_variants: list[str] = Field(..., min_length=1, max_length=6, description="Job titles employers actually use for this role, most common first")
    exclude_terms: list[str] = Field(default_factory=list, max_length=6, description="Words that mark a different role, e.g. 'civil' for software engineers")
    strategy: str = Field(..., description="1-2 sentences on how the search will proceed")
    assumptions: list[str] = Field(default_factory=list)


class PlanReview(BaseModel):
    """The user's response at the plan-approval interrupt."""

    approved: bool
    edited_plan: SearchPlan | None = None
    feedback: str | None = None


class ToolCallRecord(BaseModel):
    query: str
    page: int
    max_days_old: int
    source: str = Field("llm", description="'llm' if the model chose this call, 'fallback' if Python did")
    provider: str | None = Field(None, description="Jobs API that answered: adzuna or jooble")
    cached: bool = Field(False, description="Replayed from the local cache instead of calling the API")
    returned: int = 0
    total_available: int | None = Field(None, description="Adzuna's total match count for the query")
    error: str | None = None


class SearchAttempt(BaseModel):
    """One fetch round (initial or retry). Feeds run notes and the retry history."""

    round: int
    started_at: datetime
    max_days_old: int
    broadening: list[str] = Field(default_factory=list, description="What was changed vs. the previous round")
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    llm_rationale: str | None = Field(None, description="The model's stated reason for its tool calls")
    raw_records: int = 0
    duplicates: int = 0
    excluded: dict[str, int] = Field(default_factory=dict, description="Filter reason -> count")
    new_unique_postings: int = 0
    relevant_after_round: int = 0

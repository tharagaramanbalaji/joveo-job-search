"""Search plan (shown to the user for approval) and the per-round search history."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class SearchPlan(BaseModel):
    role: str
    title_variants: list[str] = Field(default_factory=list, max_length=8)
    city: str
    region: str | None = None
    country_code: str = "in"
    max_days_old: int = Field(30, ge=1, le=365)
    distance_km: int | None = Field(None, ge=1, le=100, description="Adzuna radius around the city; None = API default")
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


class PlanReview(BaseModel):
    """The user's response at the plan-approval interrupt."""

    approved: bool
    edited_plan: SearchPlan | None = None
    feedback: str | None = None


class ToolCallRecord(BaseModel):
    query: str
    page: int
    max_days_old: int
    distance_km: int | None = None
    returned: int = 0
    error: str | None = None


class SearchAttempt(BaseModel):
    """One fetch round (initial or retry). Feeds run notes and the retry history."""

    round: int
    started_at: datetime
    broadening: list[str] = Field(default_factory=list, description="What was changed vs. the previous round")
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    new_unique_postings: int = 0
    relevant_after_round: int = 0

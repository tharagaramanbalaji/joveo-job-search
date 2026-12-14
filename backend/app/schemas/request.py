"""Hiring request intake and the LLM's interpretation of it."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import Seniority, WorkArrangement


class HiringRequest(BaseModel):
    """What the user submitted. Role and location are free text and may be vague."""

    raw_text: str | None = Field(None, description="Optional free-text request, e.g. 'Find engineers in Texas'")
    role: str | None = None
    location: str | None = None
    seniority: Seniority | None = None
    work_arrangement: WorkArrangement | None = None
    number_of_hires: int | None = Field(None, ge=1, le=10_000)
    currency: str | None = Field(None, min_length=3, max_length=3)
    additional_context: str | None = Field(None, max_length=2000)

    @field_validator("role", "location", "raw_text", "additional_context")
    @classmethod
    def _strip_blank(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None

    @field_validator("currency")
    @classmethod
    def _upper(cls, v: str | None) -> str | None:
        return v.upper() if v else v

    def has_any_input(self) -> bool:
        return bool(self.raw_text or self.role or self.location)


class ClarificationQuestion(BaseModel):
    id: str = Field(..., description="Short stable key, e.g. 'role_discipline' or 'city'")
    field: str = Field(..., description="Which request field this resolves: role, location, seniority, ...")
    question: str
    options: list[str] = Field(default_factory=list, description="Suggested answers; the user may type their own")


class RequestInterpretation(BaseModel):
    """Structured LLM output for the interpret node. The LLM must not invent a missing role or location."""

    role: str | None = Field(None, description="Specific job title, or null if the request gives none")
    location_city: str | None = Field(None, description="A single city, or null if only a state/country/none was given")
    location_region: str | None = Field(None, description="State/region if stated, e.g. 'Texas', 'Karnataka'")
    country_code: str | None = Field(None, description="ISO 3166-1 alpha-2, lower case, e.g. 'in', 'us'")
    seniority: Seniority = Seniority.ANY
    work_arrangement: WorkArrangement = WorkArrangement.ANY
    is_clear: bool = Field(..., description="True only if role is specific enough and location is a single city")
    ambiguity_reasons: list[str] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list, max_length=3)
    assumptions: list[str] = Field(default_factory=list, description="Anything inferred rather than stated")

    @field_validator("country_code")
    @classmethod
    def _lower(cls, v: str | None) -> str | None:
        return v.lower() if v else v


class ClarificationExchange(BaseModel):
    """One round of questions and the user's answers. Kept for the brief's run notes."""

    round: int
    questions: list[ClarificationQuestion]
    answers: dict[str, str] = Field(default_factory=dict, description="question id -> user answer")

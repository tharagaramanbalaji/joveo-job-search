"""Shared enums and small types."""

from __future__ import annotations

from enum import Enum


class Confidence(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class OutlookLabel(str, Enum):
    FAVOURABLE = "Favourable"
    COMPETITIVE = "Competitive"
    HARD_TO_FILL = "Hard to fill"


class WorkArrangement(str, Enum):
    ONSITE = "onsite"
    HYBRID = "hybrid"
    REMOTE = "remote"
    ANY = "any"


class Seniority(str, Enum):
    INTERN = "intern"
    ENTRY = "entry"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    ANY = "any"


class SalaryPeriod(str, Enum):
    HOUR = "hour"
    DAY = "day"
    MONTH = "month"
    YEAR = "year"
    UNKNOWN = "unknown"


class RunStatus(str, Enum):
    """What the UI shows. Derived from graph state, never stored separately from it."""

    RUNNING = "running"
    AWAITING_CLARIFICATION = "awaiting_clarification"
    AWAITING_PLAN_APPROVAL = "awaiting_plan_approval"
    RETRYING_SEARCH = "retrying_search"
    COMPLETED = "completed"
    INSUFFICIENT_DATA = "insufficient_data"
    CANCELLED = "cancelled"
    FAILED = "failed"

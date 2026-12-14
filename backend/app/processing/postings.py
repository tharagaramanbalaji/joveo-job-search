"""Turn raw Adzuna records into clean, unique, in-scope ``Posting`` objects.

Order of operations (each step is counted so the brief can report it):
1. normalize  - parse fields, strip HTML, keep the raw record; drop unusable records
2. location   - drop postings outside the requested city/region
3. date       - drop postings older than the round's max_days_old (defensive; the API filters too)
4. dedupe     - same source id, or the same employer + title + location (a cross-post, also
                across providers)
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from app.domain import currency_for_country
from app.processing.locations import matches_location
from app.processing.text import clean_text, normalize_company, normalize_title
from app.schemas import Posting, SalaryInfo, SearchPlan

log = logging.getLogger(__name__)


class ProcessResult(BaseModel):
    new_postings: dict[str, Posting] = Field(default_factory=dict)
    raw_records: int = 0
    duplicates: int = 0
    excluded: dict[str, int] = Field(default_factory=dict)

    def exclude(self, reason: str) -> None:
        self.excluded[reason] = self.excluded.get(reason, 0) + 1


_FRACTION = re.compile(r"(\.\d{6})\d+")



TRACKING_URL_KEYS = ("redirect_url", "link")


def strip_query(url: str | None) -> str | None:
    """Drop the query string. Adzuna puts the caller's app_id in ``utm_source`` on every
    redirect URL, so URLs are stored and shown without it."""
    if not url:
        return url
    return url.split("?", 1)[0]


def sanitize_raw(raw: dict) -> dict:
    return {k: strip_query(v) if k in TRACKING_URL_KEYS and isinstance(v, str) else v for k, v in raw.items()}

def parse_created(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        # Jooble sends 7 fractional digits ("...T00:00:00.0000000"); trim to microseconds.
        dt = datetime.fromisoformat(_FRACTION.sub(r"\1", value.strip()).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _float(value: Any) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def normalize_record(raw: dict, *, query: str, fetch_round: int, country: str, provider: str = "adzuna") -> Posting | None:
    """Map one source record to a Posting, or None if it is unusable."""
    if provider == "jooble":
        return normalize_jooble_record(raw, query=query, fetch_round=fetch_round, country=country)
    return normalize_adzuna_record(raw, query=query, fetch_round=fetch_round, country=country)


def normalize_adzuna_record(raw: dict, *, query: str, fetch_round: int, country: str) -> Posting | None:
    """Map one Adzuna result to a Posting, or None if it has no id or title."""
    source_id = str(raw.get("id") or "").strip()
    title = clean_text(raw.get("title"))
    if not source_id or not title:
        return None
    company = clean_text((raw.get("company") or {}).get("display_name")) or None
    location = raw.get("location") or {}
    area = [str(a) for a in (location.get("area") or []) if a]
    category = (raw.get("category") or {}).get("label")
    predicted = str(raw.get("salary_is_predicted", "0")).strip() in ("1", "true", "True")

    return Posting(
        posting_id=f"adz_{source_id}",
        source="adzuna",
        source_id=source_id,
        url=strip_query(raw.get("redirect_url")),
        title=title,
        normalized_title=normalize_title(title),
        company=company,
        normalized_company=normalize_company(company),
        location=clean_text(location.get("display_name")) or None,
        location_area=area,
        created_at=parse_created(raw.get("created")),
        description=clean_text(raw.get("description")),
        contract_time=raw.get("contract_time"),
        contract_type=raw.get("contract_type"),
        category=category,
        salary=SalaryInfo(
            raw_min=_float(raw.get("salary_min")),
            raw_max=_float(raw.get("salary_max")),
            currency=currency_for_country(country, "INR"),
            is_predicted=predicted,
        ),
        found_by_query=query,
        fetch_round=fetch_round,
        raw=sanitize_raw(raw),
    )


def normalize_jooble_record(raw: dict, *, query: str, fetch_round: int, country: str) -> Posting | None:
    """Map one Jooble result to a Posting. Jooble gives salary as free text (no estimate flag), so
    amounts are parsed later in compensation analysis and the text is kept verbatim. When no id is
    present, a hash of the link gives a stable one."""
    title = clean_text(raw.get("title"))
    link = raw.get("link")
    source_id = str(raw.get("id") or "").strip() or (hashlib.sha1(link.encode()).hexdigest()[:16] if link else "")
    if not source_id or not title:
        return None
    company = clean_text(raw.get("company")) or None
    location = clean_text(raw.get("location")) or None
    salary_text = clean_text(raw.get("salary")) or None
    return Posting(
        posting_id=f"jbl_{source_id}",
        source="jooble",
        source_id=source_id,
        url=strip_query(link),
        title=title,
        normalized_title=normalize_title(title),
        company=company,
        normalized_company=normalize_company(company),
        location=location,
        location_area=[part.strip() for part in (location or "").split(",") if part.strip()],
        created_at=parse_created(raw.get("updated")),
        description=clean_text(raw.get("snippet")),
        contract_time=clean_text(raw.get("type")) or None,
        salary=SalaryInfo(raw_text=salary_text, currency=currency_for_country(country, "INR")),
        found_by_query=query,
        fetch_round=fetch_round,
        raw=sanitize_raw(raw),
    )


def dedupe_key(p: Posting) -> tuple:
    """Content key for cross-posted listings. Employer + title + location identifies the same
    opening; when the employer is unknown we add a description prefix so unrelated anonymous
    postings are not merged."""
    location = (p.location or "").lower()
    if p.normalized_company:
        return (p.normalized_company, p.normalized_title, location)
    return (None, p.normalized_title, location, p.description[:120].lower())


def process_batch(
    batch: list[dict],
    *,
    plan: SearchPlan,
    max_days_old: int,
    fetch_round: int,
    existing: dict[str, Posting],
    now: datetime | None = None,
) -> ProcessResult:
    """Process one round's raw records against everything already collected."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=max_days_old)
    result = ProcessResult(raw_records=len(batch))
    seen_ids = set(existing)
    seen_keys = {dedupe_key(p) for p in existing.values()}

    for item in batch:
        raw, query = item.get("record") or {}, item.get("query", "")
        posting = normalize_record(
            raw, query=query, fetch_round=fetch_round, country=plan.country_code, provider=item.get("provider", "adzuna")
        )
        if posting is None:
            result.exclude("missing id or title")
            continue
        if not matches_location(plan.city, posting.location, posting.location_area):
            result.exclude(f"outside {plan.city}")
            continue
        if posting.created_at and posting.created_at < cutoff:
            result.exclude(f"older than {max_days_old} days")
            continue
        key = dedupe_key(posting)
        if posting.posting_id in seen_ids or key in seen_keys:
            result.duplicates += 1
            continue
        seen_ids.add(posting.posting_id)
        seen_keys.add(key)
        result.new_postings[posting.posting_id] = posting

    log.info(
        "Round %d: %d raw, %d new, %d duplicates, excluded %s",
        fetch_round, result.raw_records, len(result.new_postings), result.duplicates, result.excluded,
    )
    return result

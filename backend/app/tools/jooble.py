"""Jooble jobs API client (backup source).

UNVERIFIED CONTRACT: Jooble does not publish its API reference; keys are issued through the form
at https://jooble.org/api/about. The request/response shape below follows Jooble's widely used
sample code (POST https://jooble.org/api/{key}; JSON body with keywords/location/page;
response {totalCount, jobs[]}). Parsing is defensive: unknown or missing fields are tolerated.
Verify with ``python -m scripts.check_jobs --provider jooble`` once a key is issued.

Jooble's general terms restrict republishing site content, so fetched data is only cached
locally (git-ignored) and never committed.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import httpx

from app.config import Settings
from app.tools.jobs_base import JobsApiError, JobsPage, send_with_retries


class JoobleClient:
    name = "jooble"

    def __init__(
        self,
        settings: Settings,
        http: httpx.Client | None = None,
        *,
        max_attempts: int = 3,
        backoff_base: float = 1.0,
        max_backoff: float = 20.0,
        today: date | None = None,
    ):
        self.settings = settings
        self.http = http or httpx.Client(timeout=settings.jooble_timeout_seconds)
        self.max_attempts = max_attempts
        self.backoff_base = backoff_base
        self.max_backoff = max_backoff
        self._today = today

    def configured(self) -> bool:
        key = self.settings.jooble_api_key
        return bool(key and key.get_secret_value() not in ("", "change-me"))

    def search(
        self,
        *,
        country: str,
        what: str,
        where: str,
        page: int = 1,
        max_days_old: int | None = None,
        what_exclude: list[str] | None = None,  # not supported by Jooble; relevance filtering handles it
    ) -> JobsPage:
        if not self.configured():
            raise JobsApiError("auth", "Jooble API key is not configured (JOOBLE_API_KEY)", provider=self.name)
        body: dict = {"keywords": what, "location": where, "page": str(page)}
        if max_days_old:
            today = self._today or datetime.now(UTC).date()
            body["datecreatedfrom"] = (today - timedelta(days=max_days_old)).isoformat()
        url = f"{self.settings.jooble_base_url.rstrip('/')}/{self.settings.jooble_api_key.get_secret_value()}"

        def parse(response: httpx.Response) -> JobsPage:
            data = response.json()
            jobs = data.get("jobs")
            if not isinstance(jobs, list):
                raise ValueError("no 'jobs' list")
            return JobsPage(
                results=[j for j in jobs if isinstance(j, dict)],
                count=int(data.get("totalCount") or 0),
                provider=self.name,
            )

        return send_with_retries(
            lambda: self.http.post(url, json=body, timeout=self.settings.jooble_timeout_seconds),
            parse,
            provider=self.name,
            timeout_seconds=self.settings.jooble_timeout_seconds,
            max_attempts=self.max_attempts,
            backoff_base=self.backoff_base,
            max_backoff=self.max_backoff,
        )

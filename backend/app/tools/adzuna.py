"""Adzuna jobs API client (primary source).

Docs: https://developer.adzuna.com/docs/search
Endpoint: GET {base}/jobs/{country}/search/{page}?app_id&app_key&what&where&max_days_old&...
Credentials travel as query params; they never appear in logs (see logging_setup) or in error
messages (messages are built from status codes, never from the URL).
"""

from __future__ import annotations

from typing import Any

import httpx

from app.config import Settings
from app.tools.jobs_base import JobsApiError, JobsPage, send_with_retries

# Backwards-compatible name used across the codebase and tests.
AdzunaError = JobsApiError
AdzunaPage = JobsPage


class AdzunaClient:
    name = "adzuna"

    @property
    def cache_tag(self) -> str:
        return f"title_only={self.settings.adzuna_title_only}"

    def __init__(
        self,
        settings: Settings,
        http: httpx.Client | None = None,
        *,
        max_attempts: int = 3,
        backoff_base: float = 1.0,
        max_backoff: float = 20.0,
        budget=None,
    ):
        self.settings = settings
        self.http = http or httpx.Client(timeout=settings.adzuna_timeout_seconds)
        self.max_attempts = max_attempts
        self.backoff_base = backoff_base
        self.max_backoff = max_backoff
        self.budget = budget  # optional CallBudget; every real HTTP request spends one call

    def configured(self) -> bool:
        app_id, app_key = self.settings.adzuna_app_id, self.settings.adzuna_app_key
        return bool(app_id and app_key and "change-me" not in (app_id.get_secret_value(), app_key.get_secret_value()))

    def search(
        self,
        *,
        country: str,
        what: str,
        where: str,
        page: int = 1,
        max_days_old: int | None = None,
        what_exclude: list[str] | None = None,
        results_per_page: int | None = None,
    ) -> JobsPage:
        if not self.configured():
            raise JobsApiError("auth", "Adzuna credentials are not configured (ADZUNA_APP_ID / ADZUNA_APP_KEY)", provider=self.name)
        params: dict[str, Any] = {
            "app_id": self.settings.adzuna_app_id.get_secret_value(),
            "app_key": self.settings.adzuna_app_key.get_secret_value(),
            "where": where,
            "results_per_page": results_per_page or self.settings.adzuna_results_per_page,
            "sort_by": "date",
            "content-type": "application/json",
        }
        # Plain 'what' matches anywhere in the posting text (a live check showed ~80% off-role
        # results for "data analyst"); 'title_only' restricts matching to the job title.
        params["title_only" if self.settings.adzuna_title_only else "what"] = what
        if max_days_old:
            params["max_days_old"] = max_days_old
        if what_exclude:
            params["what_exclude"] = " ".join(what_exclude)
        url = f"{self.settings.adzuna_base_url}/jobs/{country.lower()}/search/{page}"

        def parse(response: httpx.Response) -> JobsPage:
            body = response.json()
            results = body.get("results")
            if not isinstance(results, list):
                raise ValueError("no 'results' list")
            return JobsPage(
                results=[r for r in results if isinstance(r, dict)],
                count=int(body.get("count") or 0),
                provider=self.name,
            )

        return send_with_retries(
            lambda: self.http.get(url, params=params, timeout=self.settings.adzuna_timeout_seconds),
            parse,
            provider=self.name,
            timeout_seconds=self.settings.adzuna_timeout_seconds,
            max_attempts=self.max_attempts,
            backoff_base=self.backoff_base,
            max_backoff=self.max_backoff,
            before_attempt=(lambda: self.budget.spend(self.name)) if self.budget else None,
        )

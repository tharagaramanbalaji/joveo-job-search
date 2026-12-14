"""Adzuna jobs API client and the ``search_jobs`` LangChain tool.

Docs: https://developer.adzuna.com/docs/search
Endpoint: GET {base}/jobs/{country}/search/{page}?app_id&app_key&what&where&max_days_old&...

Reliability:
* Errors are classified (auth, rate_limit, timeout, server, bad_request, network) so the graph
  can decide whether to retry, skip the call, or stop the round.
* Retryable errors back off exponentially, honouring ``Retry-After`` (capped).
* Credentials travel as query params; they never appear in logs (see logging_setup) or in
  error messages (we build messages from status codes, never from the request URL).
"""

from __future__ import annotations

import logging
import time
from typing import Annotated, Any

import httpx
from langchain_core.tools import InjectedToolArg, tool
from pydantic import BaseModel, Field

from app.config import Settings

log = logging.getLogger(__name__)

RETRYABLE = {"rate_limit", "timeout", "server", "network"}


class AdzunaError(RuntimeError):
    def __init__(self, kind: str, message: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.retry_after = retry_after

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE


class AdzunaPage(BaseModel):
    results: list[dict[str, Any]] = Field(default_factory=list)
    count: int = Field(0, description="Total matches Adzuna reports for the query (not just this page)")


def _classify(response: httpx.Response) -> AdzunaError:
    status = response.status_code
    retry_after = None
    if "retry-after" in response.headers:
        try:
            retry_after = float(response.headers["retry-after"])
        except ValueError:
            retry_after = None
    if status in (401, 403):
        return AdzunaError("auth", f"Adzuna rejected the credentials (HTTP {status})", status)
    if status == 429:
        return AdzunaError("rate_limit", "Adzuna rate limit reached (HTTP 429)", status, retry_after)
    if status >= 500:
        return AdzunaError("server", f"Adzuna server error (HTTP {status})", status, retry_after)
    return AdzunaError("bad_request", f"Adzuna rejected the request (HTTP {status})", status)


class AdzunaClient:
    def __init__(
        self,
        settings: Settings,
        http: httpx.Client | None = None,
        *,
        max_attempts: int = 3,
        backoff_base: float = 1.0,
        max_backoff: float = 20.0,
    ):
        self.settings = settings
        self.http = http or httpx.Client(timeout=settings.adzuna_timeout_seconds)
        self.max_attempts = max_attempts
        self.backoff_base = backoff_base
        self.max_backoff = max_backoff

    def _credentials(self) -> tuple[str, str]:
        app_id, app_key = self.settings.adzuna_app_id, self.settings.adzuna_app_key
        if not app_id or not app_key or "change-me" in (app_id.get_secret_value(), app_key.get_secret_value()):
            raise AdzunaError("auth", "Adzuna credentials are not configured (ADZUNA_APP_ID / ADZUNA_APP_KEY)")
        return app_id.get_secret_value(), app_key.get_secret_value()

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
    ) -> AdzunaPage:
        app_id, app_key = self._credentials()
        params: dict[str, Any] = {
            "app_id": app_id,
            "app_key": app_key,
            "what": what,
            "where": where,
            "results_per_page": results_per_page or self.settings.adzuna_results_per_page,
            "sort_by": "date",
            "content-type": "application/json",
        }
        if max_days_old:
            params["max_days_old"] = max_days_old
        if what_exclude:
            params["what_exclude"] = " ".join(what_exclude)
        url = f"{self.settings.adzuna_base_url}/jobs/{country.lower()}/search/{page}"

        last: AdzunaError | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = self.http.get(url, params=params, timeout=self.settings.adzuna_timeout_seconds)
            except httpx.TimeoutException:
                last = AdzunaError("timeout", f"Adzuna did not respond within {self.settings.adzuna_timeout_seconds:.0f}s")
            except httpx.HTTPError as exc:
                last = AdzunaError("network", f"Network error calling Adzuna: {type(exc).__name__}")
            else:
                if response.status_code == 200:
                    try:
                        body = response.json()
                    except ValueError:
                        last = AdzunaError("server", "Adzuna returned a non-JSON response")
                    else:
                        results = body.get("results")
                        if not isinstance(results, list):
                            last = AdzunaError("server", "Adzuna response had no 'results' list")
                        else:
                            return AdzunaPage(results=[r for r in results if isinstance(r, dict)], count=int(body.get("count") or 0))
                else:
                    last = _classify(response)

            if not last.retryable or attempt == self.max_attempts:
                break
            delay = min(self.max_backoff, last.retry_after or self.backoff_base * 2 ** (attempt - 1))
            log.warning("Adzuna %s (attempt %d/%d), retrying in %.1fs", last.kind, attempt, self.max_attempts, delay)
            if delay > 0:
                time.sleep(delay)
        raise last


class SearchJobsArgs(BaseModel):
    """What the model may choose. Location and country are injected by the graph, never chosen."""

    query: str = Field(..., min_length=2, max_length=80, description="Job title or keywords, e.g. 'data analyst'")
    page: int = Field(1, ge=1, le=5, description="Results page; request page 2+ only for a query that returned a full page")
    max_days_old: int = Field(30, ge=1, le=90, description="Only postings newer than this many days")


def make_search_jobs_tool(client: AdzunaClient):
    """Build the ``search_jobs`` tool around a client. The schema the model sees has only
    query/page/max_days_old; ``where``, ``country`` and ``exclude`` are injected by the graph so the
    model cannot search outside the approved location."""

    @tool
    def search_jobs(
        query: str,
        page: int = 1,
        max_days_old: int = 30,
        where: Annotated[str, InjectedToolArg] = "",
        country: Annotated[str, InjectedToolArg] = "in",
        exclude: Annotated[list[str] | None, InjectedToolArg] = None,
    ) -> dict:
        """Search live job postings on Adzuna in the approved location.

        Args:
            query: Job title or keywords to search for, e.g. "data analyst".
            page: Results page (50 per page). Use 2+ only when page 1 of that query was full.
            max_days_old: Only return postings published within this many days.
        """
        result = client.search(
            country=country, what=query, where=where, page=page, max_days_old=max_days_old, what_exclude=exclude
        )
        return result.model_dump()

    return search_jobs

"""Shared pieces for job-search sources: the error type, page model, protocol and retry loop."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

# budget: our local call budget is spent; auth: credentials rejected or missing.
RETRYABLE = {"rate_limit", "timeout", "server", "network"}
FALLBACK_TRIGGERS = {"auth", "budget", "rate_limit"}


class JobsApiError(RuntimeError):
    def __init__(self, kind: str, message: str, status: int | None = None, retry_after: float | None = None, provider: str = ""):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.retry_after = retry_after
        self.provider = provider

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE


class JobsPage(BaseModel):
    results: list[dict[str, Any]] = Field(default_factory=list)
    count: int = Field(0, description="Total matches the source reports for the query (not just this page)")
    provider: str = ""
    cached: bool = False


class JobsSource(Protocol):
    name: str

    def search(
        self,
        *,
        country: str,
        what: str,
        where: str,
        page: int = 1,
        max_days_old: int | None = None,
        what_exclude: list[str] | None = None,
    ) -> JobsPage: ...


def classify_response(response: httpx.Response, provider: str) -> JobsApiError:
    """Map a non-200 response to an error kind. Messages never include the request URL,
    because the URL may carry credentials."""
    status = response.status_code
    retry_after = None
    if "retry-after" in response.headers:
        try:
            retry_after = float(response.headers["retry-after"])
        except ValueError:
            retry_after = None
    label = provider.capitalize()
    if status in (401, 403):
        return JobsApiError("auth", f"{label} rejected the credentials or the quota is used up (HTTP {status})", status, provider=provider)
    if status == 429:
        return JobsApiError("rate_limit", f"{label} rate limit reached (HTTP 429)", status, retry_after, provider)
    if status >= 500:
        return JobsApiError("server", f"{label} server error (HTTP {status})", status, retry_after, provider)
    return JobsApiError("bad_request", f"{label} rejected the request (HTTP {status})", status, provider=provider)


def send_with_retries(
    send: Callable[[], httpx.Response],
    parse: Callable[[httpx.Response], JobsPage],
    *,
    provider: str,
    timeout_seconds: float,
    max_attempts: int,
    backoff_base: float,
    max_backoff: float,
    before_attempt: Callable[[], None] | None = None,
) -> JobsPage:
    """Send a request, retrying retryable failures with exponential backoff (honouring Retry-After)."""
    last: JobsApiError | None = None
    for attempt in range(1, max_attempts + 1):
        if before_attempt:
            before_attempt()  # e.g. spend one unit of the call budget; may raise JobsApiError("budget")
        try:
            response = send()
        except httpx.TimeoutException:
            last = JobsApiError("timeout", f"{provider.capitalize()} did not respond within {timeout_seconds:.0f}s", provider=provider)
        except httpx.HTTPError as exc:
            last = JobsApiError("network", f"Network error calling {provider.capitalize()}: {type(exc).__name__}", provider=provider)
        else:
            if response.status_code == 200:
                try:
                    return parse(response)
                except (ValueError, TypeError, KeyError) as exc:
                    last = JobsApiError("server", f"{provider.capitalize()} returned an unreadable response ({exc})", provider=provider)
            else:
                last = classify_response(response, provider)

        if not last.retryable or attempt == max_attempts:
            break
        delay = min(max_backoff, last.retry_after or backoff_base * 2 ** (attempt - 1))
        log.warning("%s %s (attempt %d/%d), retrying in %.1fs", provider, last.kind, attempt, max_attempts, delay)
        if delay > 0:
            time.sleep(delay)
    raise last

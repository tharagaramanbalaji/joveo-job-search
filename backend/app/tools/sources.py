"""Composition of job sources: call budget, response cache, provider fallback and the @tool.

    search_jobs (@tool, bound to the model)
        -> CachedSource (identical searches are replayed from disk, costing no API calls)
            -> FallbackSource (adzuna first; jooble when adzuna's quota/credentials fail)
                -> AdzunaClient (+ CallBudget: stops before the free-tier quota is exceeded)
                -> JoobleClient
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from pathlib import Path
from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import BaseModel, Field

from app.config import Settings
from app.tools.adzuna import AdzunaClient
from app.tools.jobs_base import FALLBACK_TRIGGERS, JobsApiError, JobsPage
from app.tools.jooble import JoobleClient

log = logging.getLogger(__name__)


class CallBudget:
    """Persistent per-provider call counter (survives restarts) for quota-limited keys.

    Counts every real HTTP request, including retries. A limit of 0 means unlimited.
    """

    def __init__(self, path: Path, limits: dict[str, int]):
        self.path = path
        self.limits = limits
        self._lock = threading.Lock()

    def _load(self) -> dict[str, int]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}

    def used(self, provider: str) -> int:
        return self._load().get(provider, 0)

    def remaining(self, provider: str) -> int | None:
        limit = self.limits.get(provider, 0)
        return None if not limit else max(0, limit - self.used(provider))

    def spend(self, provider: str) -> None:
        with self._lock:
            counts = self._load()
            limit = self.limits.get(provider, 0)
            if limit and counts.get(provider, 0) >= limit:
                raise JobsApiError(
                    "budget",
                    f"{provider.capitalize()} call budget used up ({limit} calls); not calling the API",
                    provider=provider,
                )
            counts[provider] = counts.get(provider, 0) + 1
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(counts), encoding="utf-8")


class FallbackSource:
    """Tries providers in order. Moves to the next one only for quota/credential/rate-limit
    failures (FALLBACK_TRIGGERS); other errors (e.g. a timeout) surface so the call is reported."""

    def __init__(self, sources: list):
        if not sources:
            raise ValueError("at least one jobs source is required")
        self.sources = sources
        self.name = "+".join(s.name for s in sources)
        self.cache_tag = ";".join(getattr(s, "cache_tag", "") for s in sources)

    def search(self, **kwargs) -> JobsPage:
        errors: list[JobsApiError] = []
        for source in self.sources:
            try:
                return source.search(**kwargs)
            except JobsApiError as exc:
                errors.append(exc)
                if exc.kind not in FALLBACK_TRIGGERS or source is self.sources[-1]:
                    break
                log.warning("%s unavailable (%s); falling back to the next source", source.name, exc.kind)
        last = errors[-1]
        if len(errors) > 1:
            last = JobsApiError(last.kind, "; ".join(str(e) for e in errors), last.status, provider=last.provider)
        raise last


class CachedSource:
    """Replays identical searches from a local JSON cache (git-ignored) within a TTL.

    Purpose: keep development reruns from spending the 25 free Adzuna calls. A live run with a
    new query is never cached in advance, so demo results are always real.
    """

    def __init__(self, inner, cache_dir: Path, ttl_hours: float):
        self.inner = inner
        self.cache_dir = cache_dir
        self.ttl_seconds = ttl_hours * 3600
        self.name = inner.name

    def _key(self, kwargs: dict) -> Path:
        tag = getattr(self.inner, "cache_tag", "")
        material = json.dumps({"source": self.inner.name, "tag": tag, **kwargs}, sort_keys=True, default=str).lower()
        return self.cache_dir / f"{hashlib.sha256(material.encode()).hexdigest()[:32]}.json"

    def search(self, **kwargs) -> JobsPage:
        path = self._key(kwargs)
        if self.ttl_seconds > 0 and path.exists() and time.time() - path.stat().st_mtime < self.ttl_seconds:
            try:
                page = JobsPage.model_validate_json(path.read_text(encoding="utf-8"))
                log.info("Cache hit for %s '%s' p%s", page.provider, kwargs.get("what"), kwargs.get("page"))
                return page.model_copy(update={"cached": True})
            except ValueError:
                path.unlink(missing_ok=True)
        page = self.inner.search(**kwargs)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(page.model_dump_json(), encoding="utf-8")
        return page


def build_jobs_source(settings: Settings, *, http=None):
    """Assemble the configured providers with budget, fallback and cache."""
    budget = CallBudget(settings.jobs_cache_dir / "usage.json", {"adzuna": settings.adzuna_call_budget})
    available = {
        "adzuna": lambda: AdzunaClient(settings, http=http, budget=budget),
        "jooble": lambda: JoobleClient(settings, http=http),
    }
    sources = [available[name]() for name in settings.jobs_provider_list if name in available]
    source = FallbackSource(sources)
    if settings.jobs_cache_enabled:
        source = CachedSource(source, settings.jobs_cache_dir / "responses", settings.jobs_cache_ttl_hours)
    return source


class SearchJobsArgs(BaseModel):
    """What the model may choose. Location and country are injected by the graph, never chosen."""

    query: str = Field(..., min_length=2, max_length=80, description="Job title or keywords, e.g. 'data analyst'")
    page: int = Field(1, ge=1, le=5, description="Results page; request page 2+ only for a query that returned a full page")
    max_days_old: int = Field(30, ge=1, le=90, description="Only postings newer than this many days")


def make_search_jobs_tool(source):
    """Build the ``search_jobs`` tool around a jobs source. The schema the model sees has only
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
        """Search live job postings in the approved location.

        Args:
            query: Job title or keywords to search for, e.g. "data analyst".
            page: Results page. Use 2+ only when page 1 of that query was full.
            max_days_old: Only return postings published within this many days.
        """
        result = source.search(
            country=country, what=query, where=where, page=page, max_days_old=max_days_old, what_exclude=exclude
        )
        return result.model_dump()

    return search_jobs

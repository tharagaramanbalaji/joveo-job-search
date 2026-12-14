"""Shared test fixtures: isolated settings and a scripted fake LLM."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any

import pytest

from app.config import Settings
from app.llm.client import LLMError


class FakeLLM:
    """Implements ``StructuredLLM``. Responses are scripted per schema name, consumed in order;
    the last one repeats. A response may be a model instance, a callable(user_prompt) -> model,
    or an Exception to raise."""

    def __init__(self, script: dict[str, list[Any]] | None = None):
        self.script: dict[str, list[Any]] = {k: list(v) for k, v in (script or {}).items()}
        self.calls: list[tuple[str, str]] = []
        self.counts: dict[str, int] = defaultdict(int)

    def structured(self, schema, system: str, user: str, *, tier: str = "reasoning"):
        name = schema.__name__
        self.calls.append((name, user))
        self.counts[name] += 1
        queue = self.script.get(name)
        if not queue:
            raise LLMError(f"FakeLLM has no script for {name}")
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        if isinstance(item, Callable) and not isinstance(item, type):
            item = item(user)
        return item if isinstance(item, schema) else schema.model_validate(item)


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None)


# ---------------------------------------------------------------------------------------------
# Tool calling + Adzuna fakes
# ---------------------------------------------------------------------------------------------

import json
from datetime import UTC, datetime, timedelta

import httpx
from langchain_core.messages import AIMessage

from app.tools.adzuna import AdzunaClient


class FakeToolChat:
    """Stands in for ``chat_model().bind_tools(...)``. Each invoke returns the next scripted list
    of tool calls (the last repeats). An Exception entry is raised instead."""

    def __init__(self, turns: list):
        self.turns = list(turns)
        self.prompts: list[str] = []

    def bind_tools(self, tools):
        self.bound = [t.name for t in tools]
        return self

    def invoke(self, messages):
        self.prompts.append(messages[-1].content)
        turn = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        if isinstance(turn, Exception):
            raise turn
        calls = [{"name": c.get("name", "search_jobs"), "args": c["args"], "id": f"call_{i}"} for i, c in enumerate(turn)]
        return AIMessage(content="Searching the core titles first.", tool_calls=calls)


class FakeLLMWithTools(FakeLLM):
    def __init__(self, script=None, tool_turns=None):
        super().__init__(script)
        self.tool_chat = FakeToolChat(tool_turns or [[]])

    def chat_model(self, tier="reasoning"):
        return self.tool_chat


def adzuna_record(i: int, *, title="Data Analyst", company="Acme Analytics Pvt Ltd", city="Bangalore",
                  region="Karnataka", days_ago=3, salary=None, predicted=False) -> dict:
    """SYNTHETIC test record shaped like an Adzuna result (fields per developer.adzuna.com docs).
    Used only in tests; never in the real pipeline."""
    rec = {
        "id": str(1000 + i),
        "title": title,
        "company": {"display_name": company},
        "location": {"display_name": f"{city}, {region}", "area": ["India", region, city]},
        "created": (datetime.now(UTC) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "description": f"<strong>{title}</strong> role using SQL and Python. Posting {i}.",
        "redirect_url": f"https://www.adzuna.in/details/{1000 + i}",
        "contract_time": "full_time",
        "category": {"label": "IT Jobs", "tag": "it-jobs"},
        "salary_is_predicted": "1" if predicted else "0",
    }
    if salary:
        rec["salary_min"], rec["salary_max"] = salary
    return rec


class MockAdzuna:
    """A fake Adzuna HTTP server. ``pages`` maps (query_lower, page) -> list of records;
    ``errors`` maps (query_lower, page) -> list of HTTP statuses to return before succeeding."""

    def __init__(self, pages=None, default=None, errors=None, total=None):
        self.pages = {(q.lower(), p): recs for (q, p), recs in (pages or {}).items()}
        self.default = default if default is not None else []
        self.errors = {(q.lower(), p): list(s) for (q, p), s in (errors or {}).items()}
        self.total = total
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        q = (request.url.params.get("title_only") or request.url.params.get("what", "")).lower()
        page = int(request.url.path.rstrip("/").split("/")[-1])
        pending = self.errors.get((q, page))
        if pending:
            status = pending.pop(0)
            if status == "timeout":
                raise httpx.ReadTimeout("timed out", request=request)
            return httpx.Response(status, headers={"retry-after": "0"}, text="error")
        recs = self.pages.get((q, page), self.default if page == 1 else [])
        body = {"results": recs, "count": self.total if self.total is not None else len(recs)}
        return httpx.Response(200, content=json.dumps(body), headers={"content-type": "application/json"})

    def client(self, settings) -> AdzunaClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handler))
        return AdzunaClient(settings, http=http, backoff_base=0)


@pytest.fixture
def adzuna_settings() -> Settings:
    return Settings(_env_file=None, adzuna_app_id="test-id", adzuna_app_key="test-key")

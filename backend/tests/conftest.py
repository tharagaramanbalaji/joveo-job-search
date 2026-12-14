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

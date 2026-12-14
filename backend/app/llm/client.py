"""Structured-output LLM access.

Nodes depend on the small ``StructuredLLM`` protocol instead of a concrete chat model, which keeps
every LLM call typed (a Pydantic schema in, a validated instance out) and lets tests inject a
scripted fake. The Anthropic implementation adds:

* retries on malformed output, feeding the validation error back to the model;
* a fallback model when the primary keeps failing (assignment "good to have");
* SDK-level retries/timeouts for transient API errors (including free-tier 429s).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import Settings

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
Tier = Literal["reasoning", "extraction"]


class LLMError(RuntimeError):
    """Raised when no model produced valid structured output. Nodes catch this and degrade."""


class StructuredLLM(Protocol):
    def structured(self, schema: type[T], system: str, user: str, *, tier: Tier = "reasoning") -> T: ...

    def chat_model(self, tier: Tier = "reasoning"):
        """Raw LangChain chat model, for ``bind_tools`` (tool calling)."""
        ...


def invoke_with_retries(
    attempt: Callable[[str], T],
    user: str,
    *,
    max_attempts: int,
    label: str,
) -> T:
    """Call ``attempt(user_prompt)`` until it returns a valid object or attempts run out.

    On a validation/parsing failure the next attempt gets the error appended, which fixes most
    malformed outputs (missing field, wrong enum value) without changing the prompt's intent.
    """
    prompt = user
    last_error: Exception | None = None
    for n in range(1, max_attempts + 1):
        try:
            result = attempt(prompt)
            if result is None:
                raise ValueError("model returned no structured output")
            return result
        except (ValidationError, ValueError, TypeError, KeyError) as exc:
            last_error = exc
            log.warning("%s: invalid structured output (attempt %d/%d): %s", label, n, max_attempts, _short(exc))
            prompt = (
                f"{user}\n\nYour previous answer was rejected because it did not match the required "
                f"schema: {_short(exc)}\nReturn a corrected answer that matches the schema exactly."
            )
    raise LLMError(f"{label}: no valid output after {max_attempts} attempts ({_short(last_error)})")


def _short(exc: Exception | None, limit: int = 300) -> str:
    text = str(exc) if exc else "unknown error"
    return text if len(text) <= limit else text[:limit] + "..."


class ChatModelLLM:
    """``StructuredLLM`` backed by a LangChain chat model: Gemini (default) or Claude.

    The provider is a config switch so the graph, prompts and schemas are provider-independent.
    """

    def __init__(self, settings: Settings, max_attempts: int = 2):
        self._settings = settings
        self._max_attempts = max_attempts
        self._models: dict[str, object] = {}

    def _chat(self, model_name: str):
        if model_name not in self._models:
            self._models[model_name] = build_chat_model(self._settings, model_name)
        return self._models[model_name]

    def chat_model(self, tier: Tier = "reasoning"):
        """Raw chat model, used where we need ``bind_tools`` rather than structured output."""
        return self._chat(self._model_name(tier))

    def _model_name(self, tier: Tier) -> str:
        return self._settings.reasoning_model if tier == "reasoning" else self._settings.extraction_model

    def structured(self, schema: type[T], system: str, user: str, *, tier: Tier = "reasoning") -> T:
        primary = self._model_name(tier)
        fallback = self._settings.extraction_model if tier == "reasoning" else self._settings.reasoning_model
        errors = []
        for model_name in dict.fromkeys([primary, fallback]):  # de-duplicated, order kept
            runnable = self._chat(model_name).with_structured_output(schema)

            def attempt(prompt: str, _r=runnable) -> T:
                out = _r.invoke([("system", system), ("human", prompt)])
                return out if isinstance(out, schema) else schema.model_validate(out)

            try:
                return invoke_with_retries(
                    attempt, user, max_attempts=self._max_attempts, label=f"{schema.__name__}@{model_name}"
                )
            except LLMError as exc:
                errors.append(str(exc))
                log.warning("Falling back from %s: %s", model_name, exc)
            except Exception as exc:  # API errors after SDK retries (auth, quota, overload, timeout)
                errors.append(f"{model_name}: {type(exc).__name__}: {_short(exc)}")
                log.warning("LLM call failed on %s: %s", model_name, type(exc).__name__)
        raise LLMError("; ".join(errors))


def build_chat_model(settings: Settings, model_name: str):
    """Create the provider's chat model. Imports are lazy so tests never need the SDKs."""
    common = {"temperature": 0, "max_retries": 3}
    if settings.llm_provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        if settings.google_api_key is None:
            raise LLMError("GOOGLE_API_KEY is not configured")
        return ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=settings.google_api_key,
            max_output_tokens=8192,
            timeout=90,
            **common,
        )
    from langchain_anthropic import ChatAnthropic

    if settings.anthropic_api_key is None:
        raise LLMError("ANTHROPIC_API_KEY is not configured")
    return ChatAnthropic(model=model_name, api_key=settings.anthropic_api_key, max_tokens=4096, timeout=60, **common)

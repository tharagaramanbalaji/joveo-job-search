"""Verify the configured LLM key and models with one real call.

Usage (from backend/):  .venv\\Scripts\\python -m scripts.check_llm
Prints which Gemini models the key can use and whether structured output works.
Never prints the key.
"""

from __future__ import annotations

import sys

from app.config import get_settings
from app.graph.nodes.clarification import describe_request
from app.llm.client import ChatModelLLM, LLMError
from app.llm.prompts import INTERPRET_SYSTEM, INTERPRET_USER
from app.schemas import HiringRequest, RequestInterpretation


def list_gemini_models(settings) -> list[str]:
    from google import genai

    client = genai.Client(api_key=settings.google_api_key.get_secret_value())
    names = []
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if "generateContent" in actions and "gemini" in m.name:
            names.append(m.name.removeprefix("models/"))
    return sorted(names)


def main() -> int:
    settings = get_settings()
    missing = [m for m in settings.missing_credentials() if m in ("GOOGLE_API_KEY", "ANTHROPIC_API_KEY")]
    if missing:
        print(f"Missing: {', '.join(missing)}. Add it to the repo-root .env first.")
        return 1

    print(f"Provider: {settings.llm_provider}")
    print(f"Configured models: reasoning={settings.reasoning_model}, extraction={settings.extraction_model}")
    if settings.llm_provider == "google":
        try:
            available = list_gemini_models(settings)
            print(f"Key can use {len(available)} Gemini models, e.g.: {', '.join(available[:12])}")
            for name in (settings.reasoning_model, settings.extraction_model):
                print(f"  {name}: {'available' if name in available else 'NOT in list (aliases may still work)'}")
        except Exception as exc:  # noqa: BLE001 - diagnostic script
            print(f"Could not list models: {type(exc).__name__}: {exc}")

    llm = ChatModelLLM(settings)
    request = HiringRequest(role="Data Analyst", location="Bangalore")
    for tier in ("reasoning", "extraction"):
        try:
            out = llm.structured(
                RequestInterpretation,
                INTERPRET_SYSTEM,
                INTERPRET_USER.format(request=describe_request(request), clarifications="(none yet)"),
                tier=tier,
            )
            print(f"[{tier}] OK: role={out.role!r} city={out.location_city!r} country={out.country_code!r} clear={out.is_clear}")
        except LLMError as exc:
            print(f"[{tier}] FAILED: {exc}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

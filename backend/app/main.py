"""FastAPI entry point. Run routes are added in Phase 7; Phase 1 exposes health only."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.logging_setup import configure_logging

settings = get_settings()
configure_logging(settings.log_level)

app = FastAPI(title="Talent Market Scout Agent", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    missing = settings.missing_credentials()
    llm_ok = not any(m in missing for m in ("GOOGLE_API_KEY", "ANTHROPIC_API_KEY"))
    return {
        "status": "ok" if llm_ok and settings.has_jobs_source() else "degraded",
        "missing_credentials": missing,
        "jobs_providers": settings.jobs_provider_list,
        "reasoning_model": settings.reasoning_model,
        "extraction_model": settings.extraction_model,
        "jobs_country": settings.adzuna_country,
    }

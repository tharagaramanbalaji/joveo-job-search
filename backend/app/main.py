"""FastAPI entry point: health plus the run routes in ``app.api.runs``."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.runs import RunManager
from app.api.runs import router as runs_router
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
app.include_router(runs_router)


def _build_manager() -> RunManager:
    """Built on first use, so the server (and /api/health) starts even when keys are missing."""
    from langgraph.checkpoint.memory import InMemorySaver

    from app.graph.builder import build_graph
    from app.graph.runner import ScoutRunner
    from app.llm.client import ChatModelLLM

    graph = build_graph(ChatModelLLM(settings), settings, InMemorySaver())
    return RunManager(ScoutRunner(graph))


app.state.run_manager_factory = _build_manager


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

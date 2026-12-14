"""Application settings loaded from environment variables (and the repo-root .env).

Secrets use ``SecretStr`` so they never appear in logs, reprs or error messages.
Research defaults are validated here, so a bad .env fails fast at startup instead of mid-run.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # --- LLM (Gemini by default; Claude supported by switching SCOUT_LLM_PROVIDER) ---
    llm_provider: Literal["google", "anthropic"] = Field("google", alias="SCOUT_LLM_PROVIDER")
    google_api_key: SecretStr | None = Field(None, validation_alias=AliasChoices("GOOGLE_API_KEY", "GEMINI_API_KEY"))
    anthropic_api_key: SecretStr | None = None
    reasoning_model: str = Field("gemini-flash-latest", alias="SCOUT_REASONING_MODEL")
    extraction_model: str = Field("gemini-flash-lite-latest", alias="SCOUT_EXTRACTION_MODEL")
    llm_max_concurrency: int = Field(2, alias="SCOUT_LLM_MAX_CONCURRENCY", ge=1, le=10)

    # --- Adzuna ---
    adzuna_app_id: SecretStr | None = None
    adzuna_app_key: SecretStr | None = None
    adzuna_country: str = "in"
    adzuna_base_url: str = "https://api.adzuna.com/v1/api"
    adzuna_timeout_seconds: float = Field(15.0, gt=0, le=120)
    adzuna_results_per_page: int = Field(50, ge=1, le=50)
    adzuna_title_only: bool = Field(True, description="Match keywords in the job title only (Adzuna 'title_only'), not anywhere in the text")
    adzuna_call_budget: int = Field(25, ge=0, description="Max real Adzuna calls ever made from this machine; 0 = unlimited")

    # --- Jooble (backup source) ---
    jooble_api_key: SecretStr | None = None
    # Jooble runs one site per country; keys are scoped per site (live: us. works, in. returned 403).
    jooble_base_url: str = "https://{country}.jooble.org/api"
    jooble_timeout_seconds: float = Field(15.0, gt=0, le=120)

    # --- Job source composition ---
    jobs_providers: str = Field("adzuna,jooble", description="Ordered, comma-separated; later ones are fallbacks")
    jobs_cache_enabled: bool = True
    jobs_cache_ttl_hours: float = Field(72, ge=0)
    jobs_cache_dir: Path = REPO_ROOT / "backend" / ".cache"

    # --- Research defaults (handoff section 6; configurable) ---
    target_postings: int = Field(50, alias="SCOUT_TARGET_POSTINGS", ge=10, le=500)
    min_relevant_postings: int = Field(30, alias="SCOUT_MIN_RELEVANT_POSTINGS", ge=1, le=500)
    initial_days: int = Field(30, alias="SCOUT_INITIAL_DAYS", ge=1, le=365)
    max_search_retries: int = Field(2, alias="SCOUT_MAX_SEARCH_RETRIES", ge=0, le=2)
    max_clarification_rounds: int = Field(2, alias="SCOUT_MAX_CLARIFICATION_ROUNDS", ge=1, le=3)
    max_tool_calls_per_round: int = Field(3, alias="SCOUT_MAX_TOOL_CALLS_PER_ROUND", ge=1, le=20)
    extraction_batch_size: int = Field(15, alias="SCOUT_EXTRACTION_BATCH_SIZE", ge=5, le=25)
    default_currency: str = Field("INR", alias="SCOUT_DEFAULT_CURRENCY", min_length=3, max_length=3)

    # --- Server ---
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    @model_validator(mode="after")
    def _check_consistency(self) -> "Settings":
        if self.min_relevant_postings > self.target_postings:
            raise ValueError(
                "SCOUT_MIN_RELEVANT_POSTINGS cannot exceed SCOUT_TARGET_POSTINGS "
                f"({self.min_relevant_postings} > {self.target_postings})"
            )
        self.default_currency = self.default_currency.upper()
        return self

    @property
    def jobs_provider_list(self) -> list[str]:
        return [p.strip().lower() for p in self.jobs_providers.split(",") if p.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def missing_credentials(self) -> list[str]:
        """Names of credentials that are absent, for the LLM and each configured jobs provider.
        Values are never returned."""
        llm_key = "google_api_key" if self.llm_provider == "google" else "anthropic_api_key"
        provider_keys = {"adzuna": ("adzuna_app_id", "adzuna_app_key"), "jooble": ("jooble_api_key",)}
        names = [llm_key] + [k for p in self.jobs_provider_list for k in provider_keys.get(p, ())]
        return [n.upper() for n in names if not self._has(n)]

    def _has(self, name: str) -> bool:
        value = getattr(self, name)
        return value is not None and value.get_secret_value() not in ("", "change-me")

    def has_jobs_source(self) -> bool:
        """At least one configured provider has complete credentials."""
        keys = {"adzuna": ("adzuna_app_id", "adzuna_app_key"), "jooble": ("jooble_api_key",)}
        return any(all(self._has(k) for k in keys.get(p, ("_none",))) for p in self.jobs_provider_list if p in keys)


@lru_cache
def get_settings() -> Settings:
    return Settings()

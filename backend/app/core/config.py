"""Centralized, typed application configuration.

All environment-driven values used anywhere in the application must be read
from a :class:`Settings` instance (via :func:`get_settings`), never directly
via ``os.getenv`` in business logic. This keeps configuration in one place,
type-checked, and easy to override in tests.
"""

from __future__ import annotations

from enum import Enum
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Environment(str, Enum):
    """Deployment environment the application is running in."""

    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class Settings(BaseSettings):
    """Application settings sourced from environment variables / .env file.

    Values here MUST NOT contain real secrets by default — production
    secrets are supplied exclusively through the environment.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application ---
    app_env: Environment = Environment.DEVELOPMENT
    app_name: str = "MediFlow"
    log_level: str = "INFO"

    # --- Database ---
    database_url: str = Field(
        default="postgresql+psycopg://mediflow:change-me@localhost:5432/mediflow"
    )

    # --- JWT / Auth ---
    jwt_secret_key: str = Field(default="insecure-development-only-secret")
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=30, gt=0)

    # --- CORS ---
    backend_cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # --- Phase 5: Hybrid RAG (knowledge indexes only; never patient data) ---
    qdrant_url: str = Field(default="http://localhost:6333")
    qdrant_collection: str = Field(default="mediflow_knowledge")
    elasticsearch_url: str = Field(default="http://localhost:9200")
    elasticsearch_index: str = Field(default="mediflow_knowledge")
    embedding_model: str = Field(default="BAAI/bge-small-en-v1.5")
    embedding_dimension: int = Field(default=384, gt=0)
    reranker_model: str = Field(default="cross-encoder/ms-marco-MiniLM-L-6-v2")
    rag_top_k: int = Field(default=5, ge=1, le=20)
    rag_candidate_k: int = Field(default=20, ge=1, le=50)
    rag_rrf_k: int = Field(default=60, ge=1)
    rag_rerank_candidates: int = Field(default=20, ge=1, le=50)
    rag_query_max_length: int = Field(default=500, ge=1)
    rag_request_timeout_seconds: float = Field(default=10.0, gt=0)

    # --- Phase 6: LLM (OpenAI-compatible HTTP; never hardcode in agents) ---
    # Groq remains the default. Another OpenAI-compatible provider, such as
    # OpenCode Go, is selected only by setting LLM_PROVIDER, LLM_BASE_URL,
    # and LLM_MODEL. The API key is never given a default.
    llm_provider: str = Field(default="groq", min_length=1)
    llm_base_url: str = Field(default="https://api.groq.com/openai/v1")
    llm_api_key: str = Field(default="")
    llm_model: str = Field(default="openai/gpt-oss-20b")
    llm_timeout_seconds: float = Field(default=30.0, gt=0)
    llm_max_attempts: int = Field(default=3, ge=1, le=3)
    llm_temperature: float | None = Field(default=0.0)
    llm_live_tests: bool = Field(default=False)

    # --- Phase 7: bounded human-review regeneration ---
    max_regeneration_attempts: int = Field(default=2, ge=0, le=10)

    # --- Phase 9: in-process MCP tool access (no network listener) ---
    mcp_max_result_limit: int = Field(default=20, ge=1, le=50)
    mcp_statement_timeout_ms: int = Field(default=3000, ge=100, le=30_000)

    # --- Phase 10: offline evaluation (never mutates workflow state) ---
    # Live index/LLM evaluation stays opt-in, matching LLM_LIVE_TESTS.
    evaluation_live: bool = Field(default=False)
    evaluation_output_dir: str = Field(default="data/evaluation/runs")
    #: Client timeout for the **evaluation run only**. A live evaluation measures
    #: a workload whose generations routinely exceed the production transport
    #: budget, so it carries its own bound. Read only by the evaluation client
    #: factory (:func:`app.evaluation.live_llm.create_opt_in_llm_client`); the
    #: production client can never observe it.
    evaluation_llm_timeout_seconds: float = Field(default=90.0, gt=0)

    # --- Phase 12: patient file attachments --------------------------------
    # Root of the local-filesystem blob store for patient attachments. Resolved
    # exactly once, here, so no business-logic module ever reads ``os.getenv``.
    # In production this points at a mounted volume; in tests at a temporary
    # directory. An empty value is rejected rather than falling back to the
    # working directory, because "wrote patient data to an unknown path" is
    # worse than failing to start.
    file_storage_root: str = Field(default="data/patient_files", min_length=1)
    #: Hard per-file ceiling, enforced while the bytes stream in — a rejected
    #: upload is never partially written to storage. 25 MiB.
    file_max_size_bytes: int = Field(default=26_214_400, ge=1)
    #: Allow-list of accepted content types. Accepted *as declared* by the
    #: client; MediFlow does not sniff or validate file contents, so this is a
    #: hygiene control, not a malware boundary.
    file_allowed_content_types: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "application/pdf",
            "application/msword",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "image/jpeg",
            "image/png",
            "image/tiff",
            "text/plain",
            "text/csv",
        ]
    )

    @field_validator("file_allowed_content_types", mode="before")
    @classmethod
    def _split_allowed_content_types(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [item.strip().lower() for item in value.split(",") if item.strip()]
        return [item.strip().lower() for item in value]

    @field_validator("backend_cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    @property
    def is_test(self) -> bool:
        return self.app_env is Environment.TEST


@lru_cache
def get_settings() -> Settings:
    """Return a cached, process-wide :class:`Settings` instance.

    ``lru_cache`` gives us a single instance per process without resorting to
    a mutable module-level global — settings are still injected via
    ``Depends(get_settings)`` wherever a request needs them, and tests can
    call ``get_settings.cache_clear()`` to force a reload after monkeypatching
    environment variables.
    """

    return Settings()

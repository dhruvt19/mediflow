"""Centralized, typed application configuration.

All environment-driven values used anywhere in the application must be read
from a :class:`Settings` instance (via :func:`get_settings`), never directly
via ``os.getenv`` in business logic. This keeps configuration in one place,
type-checked, and easy to override in tests.
"""

from __future__ import annotations

from enum import Enum
from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Environment(str, Enum):
    """Deployment environment the application is running in."""

    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


_PLACEHOLDER_MARKERS = (
    "change-me",
    "changeme",
    "replace-me",
    "replace-with",
    "replace_with",
    "your-secret",
    "your_secret",
    "placeholder",
    "development",
    "dev-secret",
    "test-only",
    "do-not-use-in-production",
    "example",
)


def _insecure_secret(value: str, *, default: str, minimum_bytes: int) -> bool:
    folded = value.casefold()
    return (
        value == default
        or value != value.strip()
        or len(value.encode("utf-8")) < minimum_bytes
        or len(set(value)) < 8
        or any(marker in folded for marker in _PLACEHOLDER_MARKERS)
    )


def _insecure_database_url(value: str, *, default: str) -> bool:
    try:
        url = make_url(value)
        password = url.password or ""
        return (
            value == default
            or value != value.strip()
            or url.drivername != "postgresql+psycopg"
            or not url.host
            or not url.database
            or not url.username
            # Preserve TLS options, but disallow libpq host/port/user/password
            # query overrides that could replace the validated target/credentials.
            or bool(
                set(url.query)
                - {
                    "sslmode",
                    "sslrootcert",
                    "sslcert",
                    "sslkey",
                    "connect_timeout",
                    "application_name",
                }
            )
            or password.casefold() in {"postgres", "mediflow", "password", "admin"}
            or _insecure_secret(password, default="", minimum_bytes=16)
        )
    except (ArgumentError, ValueError, TypeError):
        return True


def _reject_setting(settings_type: type, loc: str, code: str, message: str) -> None:
    raise ValidationError.from_exception_data(
        settings_type.__name__,
        [
            {
                "type": PydanticCustomError(code, message),
                "loc": (loc,),
                "input": None,
            }
        ],
        hide_input=True,
    )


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
        hide_input_in_errors=True,
    )

    # --- Application ---
    app_env: Environment = Environment.DEVELOPMENT
    app_name: str = "MediFlow"
    log_level: str = "INFO"

    # --- Database ---
    database_url: str = Field(
        default="postgresql+psycopg://mediflow:change-me@localhost:5432/mediflow", repr=False
    )

    # --- JWT / Auth ---
    jwt_secret_key: str = Field(default="insecure-development-only-secret", repr=False)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=30, gt=0)

    # --- CORS ---
    backend_cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # --- Phase 5: Hybrid RAG (knowledge indexes only; never patient data) ---
    qdrant_url: str = Field(default="http://localhost:6333")
    qdrant_api_key: str = Field(default="", repr=False)
    qdrant_ingestion_api_key: str = Field(default="", repr=False)
    qdrant_collection: str = Field(default="mediflow_knowledge")
    elasticsearch_url: str = Field(default="http://localhost:9200")
    elasticsearch_username: str = Field(default="")
    elasticsearch_password: str = Field(default="", repr=False)
    elasticsearch_ingestion_username: str = Field(default="")
    elasticsearch_ingestion_password: str = Field(default="", repr=False)
    rag_separate_ingestion_credentials: bool = False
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
    # Gemini is the default. Another OpenAI-compatible provider, such as
    # OpenCode Go, is selected only by setting LLM_PROVIDER, LLM_BASE_URL,
    # and LLM_MODEL. The API key is never given a default.
    llm_provider: str = Field(default="gemini", min_length=1)
    llm_base_url: str = Field(default="https://generativelanguage.googleapis.com/v1beta/openai")
    llm_api_key: str = Field(default="")
    llm_model: str = Field(default="gemini-3.8-flash")
    llm_timeout_seconds: float = Field(default=30.0, gt=0)
    llm_max_attempts: int = Field(default=3, ge=1, le=3)
    llm_temperature: float | None = Field(default=0.0)
    llm_live_tests: bool = Field(default=False)

    # MF-05: one host, shared persistent local file across all workers.
    traffic_controls_enabled: bool | None = None  # None: on except in tests.
    traffic_store_path: str = ".runtime/traffic-control.sqlite3"
    traffic_key_secret: str = Field(default="", repr=False)
    traffic_trusted_proxies: list[str] = Field(default_factory=list)
    traffic_login_per_minute: int = Field(default=10, ge=1)
    traffic_api_per_minute: int = Field(default=300, ge=1)
    traffic_ai_per_minute: int = Field(default=20, ge=1)
    traffic_max_rows: int = Field(default=100_000, ge=10, le=1_000_000)
    provider_user_calls_per_day: int = Field(default=100, ge=1)
    provider_global_calls_per_day: int = Field(default=1000, ge=1)
    provider_concurrency: int = Field(default=4, ge=1, le=100)
    provider_user_concurrency: int = Field(default=2, ge=1, le=100)
    provider_max_input_bytes: int = Field(default=64_000, ge=1, le=1_000_000)
    provider_max_output_tokens: int = Field(default=4096, ge=1, le=32_768)
    provider_lease_seconds: int = Field(default=300, ge=1, le=86_400)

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

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> Self:
        """Staging and production refuse missing or placeholder credentials.

        Development and test keep their explicit synthetic defaults. Error
        payloads never include the secret value.
        """
        if bool(self.elasticsearch_username) != bool(self.elasticsearch_password):
            _reject_setting(
                type(self),
                "elasticsearch_password",
                "elasticsearch_configuration",
                "Elasticsearch username and password must be supplied together.",
            )
        if bool(self.elasticsearch_ingestion_username) != bool(
            self.elasticsearch_ingestion_password
        ):
            _reject_setting(
                type(self),
                "elasticsearch_ingestion_password",
                "elasticsearch_configuration",
                "Elasticsearch ingestion username and password must be supplied together.",
            )
        if self.rag_separate_ingestion_credentials and (
            not self.qdrant_api_key
            or not self.qdrant_ingestion_api_key
            or self.qdrant_api_key == self.qdrant_ingestion_api_key
            or not self.elasticsearch_username
            or not self.elasticsearch_ingestion_username
            or self.elasticsearch_username == self.elasticsearch_ingestion_username
        ):
            _reject_setting(
                type(self),
                "rag_separate_ingestion_credentials",
                "search_identity_configuration",
                "Separate configured query and ingestion identities are required.",
            )
        if self.app_env not in (Environment.PRODUCTION, Environment.STAGING):
            return self

        field_definitions = dict(type(self).model_fields)
        jwt_default = str(field_definitions["jwt_secret_key"].default)
        minimum_bytes = {"HS256": 32, "HS384": 48, "HS512": 64}[self.jwt_algorithm]
        if _insecure_secret(self.jwt_secret_key, default=jwt_default, minimum_bytes=minimum_bytes):
            _reject_setting(
                type(self),
                "jwt_secret_key",
                "jwt_signing_configuration",
                "Secure explicit JWT signing configuration is required for staging/production.",
            )
        database_default = str(field_definitions["database_url"].default)
        if _insecure_database_url(self.database_url, default=database_default):
            _reject_setting(
                type(self),
                "database_url",
                "database_configuration",
                "A non-placeholder database URL is required for staging/production.",
            )
        if _insecure_secret(self.traffic_key_secret, default="", minimum_bytes=32):
            _reject_setting(
                type(self),
                "traffic_key_secret",
                "traffic_configuration",
                "A non-placeholder traffic authentication secret is required "
                "for staging/production.",
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    def contains_provider_credential(self, value: str) -> bool:
        """Check public metadata without exporting the provider credential.

        The caller receives only a boolean. An unset credential never matches.
        """
        return bool(self.llm_api_key and self.llm_api_key in value)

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

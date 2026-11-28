"""Centralized, typed application configuration.

All environment-driven values used anywhere in the application must be read
from a :class:`Settings` instance (via :func:`get_settings`), never directly
via ``os.getenv`` in business logic. This keeps configuration in one place,
type-checked, and easy to override in tests.
"""

from __future__ import annotations

import json
import re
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

#: One exact browser origin: scheme, host and optional port - nothing else.
_CORS_ORIGIN = re.compile(r"https?://[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?::\d{1,5})?")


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
        default="postgresql+psycopg://mediflow:change-me@127.0.0.1:5432/mediflow", repr=False
    )

    # --- JWT / Auth ---
    jwt_secret_key: str = Field(default="insecure-development-only-secret", repr=False)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=30, gt=0)
    #: ``iss`` and ``aud`` claims every access token carries and must match
    #: (AUD-041), so a token minted for another service with the same key is
    #: refused.
    jwt_issuer: str = Field(default="mediflow-api", min_length=1)
    jwt_audience: str = Field(default="mediflow", min_length=1)
    #: Consecutive wrong passwords before an account is locked (AUD-041).
    login_lockout_threshold: int = Field(default=5, ge=1, le=100)
    login_lockout_minutes: int = Field(default=15, gt=0, le=24 * 60)
    #: How long idempotency records (and the response bodies they replay) are
    #: kept before they are purged (AUD-040).
    idempotency_retention_hours: int = Field(default=24, ge=1, le=24 * 30)
    #: Owner credentials for schema changes (``alembic``, checkpoint setup,
    #: role provisioning). The API itself uses ``database_url``, which should be
    #: the least-privilege login (AUD-039 / AUD-047). Falls back to
    #: ``database_url`` when unset.
    migration_database_url: str | None = Field(default=None, repr=False)
    #: Whether API startup may create the LangGraph checkpoint tables when they
    #: are missing. ``None`` means: only in development and test (AUD-047).
    checkpoint_auto_setup: bool | None = None
    #: The MCP tool gateway has no production caller (AUD-037,
    #: docs/adr/ADR-0001-product-scope.md); it is built only when enabled.
    mcp_gateway_enabled: bool = False

    # --- CORS ---
    backend_cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # --- Phase 5: Hybrid RAG (knowledge indexes only; never patient data) ---
    # 127.0.0.1, not "localhost": on Windows "localhost" resolves to ::1 first and
    # every new connection to an IPv4-only port waits ~2 s for the refusal (AUD-027).
    qdrant_url: str = Field(default="http://127.0.0.1:6333")
    qdrant_api_key: str = Field(default="", repr=False)
    qdrant_ingestion_api_key: str = Field(default="", repr=False)
    qdrant_collection: str = Field(default="mediflow_knowledge")
    elasticsearch_url: str = Field(default="http://127.0.0.1:9200")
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
    #: Relevance cut-off on cross-encoder (ms-marco-MiniLM-L-6-v2) scores for
    #: hybrid retrieval; None disables it. Calibrated 2026-11-26 on the
    #: 20-document corpus: every golden relevant chunk scored >= -1.41 and
    #: LLM-written workflow queries >= 0.26, while 12 off-topic queries (ankle
    #: sprain, asthma, migraine, dental, tax, ...) all scored <= -9.23.
    rag_min_rerank_score: float | None = Field(default=-5.0)
    rag_query_max_length: int = Field(default=500, ge=1)
    rag_request_timeout_seconds: float = Field(default=10.0, gt=0)
    #: AUD-027: at most this many concurrent calls per model (0 = unlimited). Each
    #: call runs torch's intra-op threads; 4 keeps an 8-core host busy without
    #: thrashing. Callers that wait longer than rag_request_timeout_seconds get 503.
    rag_max_concurrent_inferences: int = Field(default=4, ge=0, le=64)
    #: Bounded cache of query embeddings (deterministic for a model); 0 disables.
    rag_query_embedding_cache_size: int = Field(default=2048, ge=0, le=100_000)
    #: AUD-027: a separate model-serving tier (``python -m app.model_server``). When
    #: set, the API sends embedding and rerank work there instead of running the
    #: models in-process. The token authenticates the API to that service.
    model_server_url: str | None = Field(default=None)
    model_server_token: str = Field(default="", repr=False)
    model_server_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    #: AUD-051 (AI-21): pin the exact model revisions; offline mode never downloads.
    embedding_model_revision: str | None = Field(default=None)
    reranker_model_revision: str | None = Field(default=None)
    rag_models_local_files_only: bool = Field(default=False)

    # --- AUD-028: observability ------------------------------------------------
    #: Bearer token Prometheus presents to scrape the metrics endpoints. Without
    #: it only a signed-in administrator can read them.
    metrics_token: str = Field(default="", repr=False)
    #: OpenTelemetry traces over OTLP/HTTP (e.g. http://otel-collector:4318/v1/traces).
    tracing_enabled: bool = Field(default=False)
    tracing_otlp_endpoint: str | None = Field(default=None)
    tracing_service_name: str = Field(default="mediflow-api", min_length=1, max_length=64)
    tracing_sample_ratio: float = Field(default=1.0, ge=0.0, le=1.0)

    # --- AUD-038: single sign-on through an OIDC identity provider ----------------
    #: Local accounts keep working; SSO links to an existing (admin-created) user.
    oidc_enabled: bool = Field(default=False)
    oidc_issuer: str | None = Field(default=None)
    oidc_client_id: str | None = Field(default=None)
    #: Defaults to ``<issuer>/.well-known/jwks.json`` (Cognito's layout).
    oidc_jwks_url: str | None = Field(default=None)
    oidc_allowed_algorithms: list[str] = Field(default_factory=lambda: ["RS256"])
    #: Refuse ID tokens that do not prove a second factor (``amr``).
    oidc_require_mfa: bool = Field(default=True)
    oidc_mfa_amr_values: list[str] = Field(
        default_factory=lambda: ["mfa", "otp", "hwk", "swk", "sms", "totp"]
    )
    oidc_clock_skew_seconds: int = Field(default=60, ge=0, le=600)

    # --- Phase 6: LLM (OpenAI-compatible HTTP; never hardcode in agents) ---
    # Gemini is the default. Another OpenAI-compatible provider, such as
    # OpenCode Go, is selected only by setting LLM_PROVIDER, LLM_BASE_URL,
    # and LLM_MODEL. The API key is never given a default.
    llm_provider: str = Field(default="gemini", min_length=1)
    llm_base_url: str = Field(default="https://generativelanguage.googleapis.com/v1beta/openai")
    llm_api_key: str = Field(default="", repr=False)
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
    #: Global request-body ceiling for every non-upload route, enforced before
    #: routing and authentication (AUD-019). 5 MiB; clinical routes stay stricter.
    request_body_max_bytes: int = Field(default=5_242_880, ge=1)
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
        if isinstance(value, str) and value.strip().startswith("["):
            # A JSON list (as in backend/.env) used to be split on commas into
            # broken origins such as '["http://localhost:3000"'.
            try:
                value = json.loads(value)
            except ValueError as exc:
                raise ValueError("BACKEND_CORS_ORIGINS is not a valid JSON list.") from exc
        origins = (
            [origin.strip() for origin in value.split(",") if origin.strip()]
            if isinstance(value, str)
            else [origin.strip() if isinstance(origin, str) else origin for origin in value]
        )
        # AUD-025: credentials are allowed cross-origin, so a wildcard or a
        # malformed origin would be a silent fail-open. Origins are exact.
        for origin in origins:
            if not isinstance(origin, str) or not _CORS_ORIGIN.fullmatch(origin):
                raise ValueError(
                    "Each CORS origin must be an exact http(s)://host[:port] origin "
                    "(no wildcard, path or trailing slash)."
                )
        return origins

    @model_validator(mode="after")
    def _validate_integrations(self) -> Self:
        """Optional integrations must be fully configured when switched on."""
        if self.oidc_enabled and not (self.oidc_issuer and self.oidc_client_id):
            _reject_setting(
                type(self),
                "oidc_enabled",
                "oidc_configuration",
                "OIDC sign-in needs OIDC_ISSUER and OIDC_CLIENT_ID.",
            )
        if self.oidc_enabled and not set(self.oidc_allowed_algorithms) <= {
            "RS256",
            "RS384",
            "RS512",
            "ES256",
            "ES384",
            "ES512",
        }:
            _reject_setting(
                type(self),
                "oidc_allowed_algorithms",
                "oidc_configuration",
                "OIDC ID tokens must use an asymmetric signature algorithm.",
            )
        if self.tracing_enabled and not self.tracing_otlp_endpoint:
            _reject_setting(
                type(self),
                "tracing_enabled",
                "tracing_configuration",
                "Tracing needs TRACING_OTLP_ENDPOINT.",
            )
        if (
            self.model_server_url
            and self.app_env in (Environment.PRODUCTION, Environment.STAGING)
            and len(self.model_server_token) < 32
        ):
            _reject_setting(
                type(self),
                "model_server_token",
                "model_server_configuration",
                "A model server needs MODEL_SERVER_TOKEN (at least 32 characters).",
            )
        return self

    @property
    def oidc_jwks_endpoint(self) -> str | None:
        if self.oidc_jwks_url:
            return self.oidc_jwks_url
        if self.oidc_issuer:
            return self.oidc_issuer.rstrip("/") + "/.well-known/jwks.json"
        return None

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
        field_definitions = dict(type(self).model_fields)
        jwt_default = str(field_definitions["jwt_secret_key"].default)
        if "app_env" not in self.model_fields_set and self.jwt_secret_key == jwt_default:
            # AUD-025: an unset APP_ENV used to mean "development" and silently
            # accepted the public default signing secret. The development default
            # now has to be chosen explicitly.
            _reject_setting(
                type(self),
                "app_env",
                "environment_configuration",
                "APP_ENV is not set. Set APP_ENV=development or APP_ENV=test explicitly "
                "to use the built-in development JWT secret, or configure JWT_SECRET_KEY.",
            )
        if self.app_env not in (Environment.PRODUCTION, Environment.STAGING):
            return self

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

    @property
    def checkpoint_setup_allowed(self) -> bool:
        """May API startup create missing checkpoint tables? (AUD-047)"""

        if self.checkpoint_auto_setup is not None:
            return self.checkpoint_auto_setup
        return self.app_env in {Environment.DEVELOPMENT, Environment.TEST}

    @property
    def requires_least_privilege_database(self) -> bool:
        """Refuse to start as a superuser or table owner (AUD-039)."""

        return self.app_env in {Environment.STAGING, Environment.PRODUCTION}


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

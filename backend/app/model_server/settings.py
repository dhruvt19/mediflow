"""Configuration of the model server, separate from the API's ``Settings``.

The API's settings refuse to load in production without database, JWT and
traffic secrets. The model server needs none of them, so it reads only what it
uses. Variable names are shared with the API wherever the meaning is the same
(``EMBEDDING_MODEL``, ``RAG_MAX_CONCURRENT_INFERENCES``, ...), so one
environment file can configure both consistently.
"""

from __future__ import annotations

from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import Environment

#: Minimum bearer-token length outside development and test.
MIN_TOKEN_LENGTH = 32
#: Worst-case bytes per character of a JSON-encoded text (``\\u00XX`` escapes).
_JSON_BYTES_PER_CHAR = 6
#: JSON framing, field names and the query, on top of the texts themselves.
_BODY_OVERHEAD_BYTES = 64 * 1024


class ModelServerSettings(BaseSettings):
    """Environment-driven settings for ``python -m app.model_server``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    #: Unset counts as neither development nor test, so a token is required.
    app_env: Environment | None = None
    log_level: str = "INFO"

    model_server_host: str = Field(default="127.0.0.1", min_length=1)
    model_server_port: int = Field(default=8090, ge=1, le=65535)
    #: Bearer token the API presents. Empty disables authentication, which is
    #: refused outside development and test.
    model_server_token: str = Field(default="", repr=False)
    #: Request bounds: texts per request, characters per text, characters in all.
    model_server_max_texts: int = Field(default=64, ge=1, le=1024)
    model_server_max_text_chars: int = Field(default=8192, ge=1, le=100_000)
    model_server_max_request_chars: int = Field(default=262_144, ge=1, le=4_194_304)
    #: Seconds a client is told to wait after a 503 (overload or still loading).
    model_server_retry_after_seconds: int = Field(default=2, ge=1, le=300)

    embedding_model: str = Field(default="BAAI/bge-small-en-v1.5", min_length=1)
    embedding_dimension: int = Field(default=384, gt=0)
    reranker_model: str = Field(default="cross-encoder/ms-marco-MiniLM-L-6-v2", min_length=1)
    embedding_model_revision: str | None = Field(default=None)
    reranker_model_revision: str | None = Field(default=None)
    rag_models_local_files_only: bool = Field(default=False)
    #: Concurrent inferences per model; a request waits at most
    #: ``rag_request_timeout_seconds`` for a slot, then gets 503 + Retry-After.
    rag_max_concurrent_inferences: int = Field(default=4, ge=0, le=64)
    rag_request_timeout_seconds: float = Field(default=10.0, gt=0)
    rag_query_embedding_cache_size: int = Field(default=2048, ge=0, le=100_000)

    @model_validator(mode="after")
    def _require_token_outside_development(self) -> Self:
        token = self.model_server_token
        if token != token.strip():
            raise ValueError("MODEL_SERVER_TOKEN must not start or end with whitespace.")
        relaxed = self.app_env in (Environment.DEVELOPMENT, Environment.TEST)
        if not relaxed and len(token) < MIN_TOKEN_LENGTH:
            raise ValueError(
                f"MODEL_SERVER_TOKEN of at least {MIN_TOKEN_LENGTH} characters is required "
                "unless APP_ENV is development or test."
            )
        if self.model_server_max_text_chars > self.model_server_max_request_chars:
            raise ValueError(
                "MODEL_SERVER_MAX_TEXT_CHARS cannot exceed MODEL_SERVER_MAX_REQUEST_CHARS."
            )
        return self

    @property
    def authentication_required(self) -> bool:
        return bool(self.model_server_token)

    @property
    def max_body_bytes(self) -> int:
        """Transport bound derived from the character bounds, checked before parsing."""

        return self.model_server_max_request_chars * _JSON_BYTES_PER_CHAR + _BODY_OVERHEAD_BYTES

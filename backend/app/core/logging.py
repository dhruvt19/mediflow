"""Foundational application logging.

Phase 1 only needs basic, structured, secret-free logging — a full
observability stack (metrics, tracing, log aggregation) belongs to a later
phase.
"""

from __future__ import annotations

import logging
import sys

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"

# Fields that must never be emitted to logs even if a caller accidentally
# passes them through `extra=`. Enforced defensively in `configure_logging`.
_SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "jwt",
    "secret",
    "api_key",
    "llm_api_key",
}


class _RedactSensitiveFilter(logging.Filter):
    """Drop obviously sensitive keys from structured log ``extra`` fields."""

    def filter(self, record: logging.LogRecord) -> bool:
        for key in _SENSITIVE_KEYS:
            if hasattr(record, key):
                setattr(record, key, "***REDACTED***")
        return True


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root logging once at application startup."""

    root_logger = logging.getLogger()
    root_logger.setLevel(log_level.upper())

    # Avoid duplicate handlers if configure_logging is called more than once
    # (e.g. once from app startup, once from a test fixture).
    if root_logger.handlers:
        return

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    handler.addFilter(_RedactSensitiveFilter())
    root_logger.addHandler(handler)

    # Quiet noisy third-party loggers unless we're actively debugging.
    logging.getLogger("uvicorn.access").setLevel(log_level.upper())


def get_logger(name: str) -> logging.Logger:
    """Return a module-scoped logger. Prefer this over ``logging.getLogger``
    directly so logger naming stays consistent across the codebase."""

    return logging.getLogger(name)

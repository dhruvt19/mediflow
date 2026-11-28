"""Foundational application logging.

Phase 1 only needs basic, structured, secret-free logging — a full
observability stack (metrics, tracing, log aggregation) belongs to a later
phase.
"""

from __future__ import annotations

import json
import logging
import sys
import traceback
from datetime import UTC, datetime

from opentelemetry import trace

from app.core.observability import trace_context

# Runtime-owned marker; third-party handler classes do not declare this field.
_HANDLER_MARKER = "_mediflow"


class StructuredFormatter(logging.Formatter):
    """Allow-list telemetry fields; never serialize messages or exception chains.

    Legacy messages remain available to in-process logging consumers. At the
    output boundary arbitrary messages/extra values are deliberately omitted:
    blacklist redaction cannot reliably identify clinical text or credentials.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "severity": record.levelname,
            "component": record.name,
            "event": getattr(record, "event", "application.log"),
        }
        for key in (
            "operation",
            "outcome",
            "duration_ms",
            "error_category",
            "error_type",
            "correlation_id",
            "request_correlation_id",
            "workflow_id",
            "attempt",
            "retry_count",
            "validation",
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "route",
            "method",
            "http_status",
            # AUD-028: fixed identifiers that make an AI failure diagnosable
            # (set by app.llm.observability; codes and config names only).
            "error_code",
            "agent",
            "prompt_version",
            "model",
            "retry_after_seconds",
            # Set only from app.db.startup.DatabaseIdentity: host:port/db, no credentials.
            "database_target",
            "schema_revision",
            "server_version",
            "system_identifier",
        ):
            value = getattr(record, key, trace_context.get().get(key))
            if isinstance(value, str | int | float):
                payload[key] = value[:256] if isinstance(value, str) else value
        span_context = trace.get_current_span().get_span_context()
        if span_context.is_valid:
            # AUD-028: correlate a log line with its distributed trace.
            payload["trace_id"] = f"{span_context.trace_id:032x}"
            payload["span_id"] = f"{span_context.span_id:016x}"
        if record.exc_info and record.exc_info[1] is not None:
            payload.update(_safe_exception(record.exc_info[1]))
        return json.dumps(payload, ensure_ascii=True)


#: Innermost frames kept for an exception's location (AUD-028).
_MAX_STACK_FRAMES = 12


def _safe_exception(error: BaseException) -> dict[str, str]:
    """Exception type and code locations only (AUD-028).

    Messages, arguments and locals are never serialized: they can contain
    clinical text or credentials. ``module:function:line`` per frame, innermost
    last, is enough to find the failing code without exposing any data.
    """
    frames = traceback.extract_tb(error.__traceback__)[-_MAX_STACK_FRAMES:]
    stack = " > ".join(
        f"{frame.filename.replace(chr(92), '/').rsplit('/', 1)[-1]}:{frame.name}:{frame.lineno}"
        for frame in frames
    )
    return {"exception_type": type(error).__name__, "stack": stack[:2000]}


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

    # Uvicorn can own console handlers before importing the application. Keep
    # their destinations, but apply the same privacy boundary to their output.
    for logger in (
        root_logger,
        logging.getLogger("uvicorn"),
        logging.getLogger("uvicorn.error"),
        logging.getLogger("uvicorn.access"),
    ):
        for existing in logger.handlers:
            if type(existing) is logging.StreamHandler:
                existing.setFormatter(StructuredFormatter())

    # Avoid duplicate handlers if configure_logging is called more than once
    # (e.g. once from app startup, once from a test fixture).
    if any(getattr(handler, _HANDLER_MARKER, False) for handler in root_logger.handlers):
        return

    handler = next(
        (existing for existing in root_logger.handlers if type(existing) is logging.StreamHandler),
        None,
    )
    if handler is None:
        handler = logging.StreamHandler(stream=sys.stdout)
        root_logger.addHandler(handler)
    handler.setFormatter(StructuredFormatter())
    setattr(handler, _HANDLER_MARKER, True)
    handler.addFilter(_RedactSensitiveFilter())

    # Quiet noisy third-party loggers unless we're actively debugging.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return a module-scoped logger. Prefer this over ``logging.getLogger``
    directly so logger naming stays consistent across the codebase."""

    return logging.getLogger(name)

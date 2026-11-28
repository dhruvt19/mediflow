"""LLM execution logs without secrets or full patient records.

Observability only. Nothing here affects request construction, retry
behaviour, or evaluation semantics; the only side effect is a log record.

Token usage is recorded only when the provider actually returned it. When it
is not available the field is recorded as ``unavailable`` - never estimated.
"""

from __future__ import annotations

from app.core.logging import get_logger
from app.llm.types import LlmRequest, LlmResult

logger = get_logger(__name__)

#: Rendered in place of a token count the provider did not return.
UNAVAILABLE = "unavailable"


def _usage(value: int | None) -> str | int:
    """A returned count, or an explicit marker that none was returned."""

    return UNAVAILABLE if value is None else value


def log_llm_success(result: LlmResult, *, validation: str = "ok") -> None:
    usage = result.usage
    logger.info(
        "LLM execution succeeded (agent=%s, prompt_version=%s, model=%s, "
        "workflow_id=%s, case_id=%s, attempt=%s, retry_count=%s, "
        "latency_ms=%.1f, validation=%s, prompt_tokens=%s, "
        "completion_tokens=%s, total_tokens=%s)",
        result.agent_name,
        result.prompt_version,
        result.model,
        result.workflow_id,
        result.case_id or "-",
        result.retry_count + 1,
        result.retry_count,
        result.latency_ms,
        validation,
        _usage(usage.prompt_tokens),
        _usage(usage.completion_tokens),
        _usage(usage.total_tokens),
        extra={
            "event": "llm.validation",
            "operation": "llm.complete",
            "workflow_id": result.workflow_id,
            "outcome": "success",
            "duration_ms": result.latency_ms,
            "validation": validation,
            "attempt": result.retry_count + 1,
            "retry_count": result.retry_count,
            "prompt_tokens": _usage(usage.prompt_tokens),
            "completion_tokens": _usage(usage.completion_tokens),
            "total_tokens": _usage(usage.total_tokens),
        },
    )


def log_llm_failure(
    request: LlmRequest,
    *,
    model: str,
    latency_ms: float,
    attempt: int,
    retry_count: int,
    error_code: str,
    error_type: str | None = None,
    retry_after: float | None = None,
) -> None:
    """One record per failed attempt.

    ``latency_ms`` is cumulative over the whole ``complete_structured`` call,
    including earlier attempts; ``attempt`` is the 1-based attempt number and
    ``retry_count`` the 0-based count of retries already spent.

    The JSON log line drops the message text, so the fields that make a failure
    diagnosable are passed as allow-listed extras (AUD-028): the error code and
    class, the agent and prompt version, the configured model name and any
    provider ``Retry-After``. None of them carries clinical or credential text.
    """

    diagnostics: dict[str, object] = {
        "error_code": error_code,
        "agent": request.agent_name,
        "prompt_version": request.prompt_version,
        "model": model,
    }
    if error_type:
        diagnostics["error_type"] = error_type
    if retry_after is not None:
        diagnostics["retry_after_seconds"] = float(retry_after)

    logger.warning(
        "LLM execution failed (agent=%s, prompt_version=%s, model=%s, "
        "workflow_id=%s, case_id=%s, attempt=%s, retry_count=%s, "
        "latency_ms=%.1f, validation=failed, error_code=%s, "
        "prompt_tokens=%s, completion_tokens=%s, total_tokens=%s)",
        request.agent_name,
        request.prompt_version,
        model,
        request.workflow_id,
        request.case_id or "-",
        attempt,
        retry_count,
        latency_ms,
        error_code,
        # No provider response reached the client, so no usage exists.
        UNAVAILABLE,
        UNAVAILABLE,
        UNAVAILABLE,
        extra={
            "event": "llm.validation",
            "operation": "llm.complete",
            "workflow_id": request.workflow_id,
            "outcome": "failure",
            "duration_ms": latency_ms,
            "validation": "failed",
            "attempt": attempt,
            "retry_count": retry_count,
            "error_category": {
                "llm_timeout": "dependency_timeout",
                "llm_schema_invalid": "structured_output",
            }.get(error_code, "provider"),
            **diagnostics,
        },
    )

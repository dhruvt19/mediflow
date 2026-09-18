"""LLM execution logs without secrets or full patient records."""

from __future__ import annotations

from app.core.logging import get_logger
from app.llm.types import LlmRequest, LlmResult

logger = get_logger(__name__)


def log_llm_success(result: LlmResult, *, validation: str = "ok") -> None:
    usage = result.usage
    logger.info(
        "LLM execution succeeded (agent=%s, prompt_version=%s, model=%s, "
        "workflow_id=%s, latency_ms=%.1f, retries=%s, validation=%s, "
        "prompt_tokens=%s, completion_tokens=%s, total_tokens=%s)",
        result.agent_name,
        result.prompt_version,
        result.model,
        result.workflow_id,
        result.latency_ms,
        result.retry_count,
        validation,
        usage.prompt_tokens,
        usage.completion_tokens,
        usage.total_tokens,
    )


def log_llm_failure(
    request: LlmRequest,
    *,
    model: str,
    latency_ms: float,
    retry_count: int,
    error_code: str,
) -> None:
    logger.warning(
        "LLM execution failed (agent=%s, prompt_version=%s, model=%s, "
        "workflow_id=%s, latency_ms=%.1f, retries=%s, validation=failed, "
        "error_code=%s)",
        request.agent_name,
        request.prompt_version,
        model,
        request.workflow_id,
        latency_ms,
        retry_count,
        error_code,
    )

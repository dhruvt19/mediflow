"""Complete an LLM call, parse JSON, and validate a Pydantic model with retries."""

from __future__ import annotations

import time
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.exceptions import (
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
    LlmRateLimitError,
    LlmSchemaError,
    LlmTimeoutError,
)
from app.llm.json_parse import parse_json_object
from app.llm.observability import log_llm_failure, log_llm_success
from app.llm.types import LlmRequest, LlmResult

T = TypeVar("T", bound=BaseModel)

_RETRYABLE = (LlmTimeoutError, LlmRateLimitError, LlmProviderError, LlmSchemaError)


def complete_structured(
    client: object,
    request: LlmRequest,
    model_type: type[T],
    *,
    max_attempts: int | None = None,
) -> tuple[T, LlmResult]:
    """At most 3 attempts for timeout, provider, rate-limit, or schema failures."""

    attempts = max_attempts if max_attempts is not None else get_settings().llm_max_attempts
    attempts = max(1, min(attempts, 3))
    started = time.perf_counter()
    last_error: Exception | None = None
    model_name = getattr(client, "model_name", "unknown")

    for attempt in range(attempts):
        try:
            raw: LlmResult = client.complete(request)  # type: ignore[attr-defined]
            parsed = parse_json_object(raw.content)
            try:
                structured = model_type.model_validate(parsed)
            except ValidationError as exc:
                raise LlmSchemaError() from exc
            result = LlmResult(
                content=raw.content,
                model=raw.model,
                prompt_version=request.prompt_version,
                agent_name=request.agent_name,
                latency_ms=(time.perf_counter() - started) * 1000,
                retry_count=attempt,
                usage=raw.usage,
                workflow_id=request.workflow_id,
                case_id=request.case_id,
            )
            log_llm_success(result, validation="ok")
            return structured, result
        except LlmNotConfiguredError:
            raise
        except LlmFatalProviderError as exc:
            log_llm_failure(
                request,
                model=model_name,
                latency_ms=(time.perf_counter() - started) * 1000,
                attempt=attempt + 1,
                retry_count=attempt,
                error_code=getattr(exc, "error_code", "llm_provider_failed"),
            )
            raise
        except _RETRYABLE as exc:
            last_error = exc
            log_llm_failure(
                request,
                model=model_name,
                latency_ms=(time.perf_counter() - started) * 1000,
                attempt=attempt + 1,
                retry_count=attempt,
                error_code=getattr(exc, "error_code", "llm_provider_failed"),
            )
            if attempt >= attempts - 1:
                raise
    assert last_error is not None
    raise last_error

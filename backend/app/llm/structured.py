"""Complete an LLM call, parse JSON, and validate a Pydantic model with retries."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from random import uniform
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
    LlmUnavailableError,
)
from app.core.logging import get_logger
from app.core.observability import observed
from app.llm.json_parse import parse_json_object
from app.llm.observability import log_llm_failure, log_llm_success
from app.llm.prompt_fingerprint import template_sha256
from app.llm.types import LlmRequest, LlmResult

T = TypeVar("T", bound=BaseModel)
logger = get_logger(__name__)

_RETRYABLE = (LlmTimeoutError, LlmRateLimitError, LlmProviderError, LlmSchemaError)
#: Longest provider-requested wait honoured before a retry. Longer cooldowns
#: (for example a daily limit) are returned to the caller at once.
_UNAVAILABLE_MAX_WAIT_SECONDS = 10
_RATE_LIMIT_MAX_WAIT_SECONDS = 60


@observed("llm.complete")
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
    # The validator alone cannot teach a provider which JSON keys to return.
    # Several agents have optional fields, so an unrelated JSON object could
    # otherwise validate as an empty result. Supply the actual local contract
    # on every typed call, including providers without constrained decoding.
    request = replace(
        request,
        system_prompt=(
            request.system_prompt
            + "\n\nReturn only a JSON object matching this output JSON Schema. "
            "Use these property names exactly; do not return the schema itself.\n"
            + json.dumps(model_type.model_json_schema(), ensure_ascii=False)
        ),
    )
    started = time.perf_counter()
    last_error: Exception | None = None
    model_name = getattr(client, "model_name", "unknown")
    provider = getattr(client, "provider_name", None)
    template = template_sha256(request)

    for attempt in range(attempts):
        try:
            raw: LlmResult = client.complete(request)  # type: ignore[attr-defined]
            parsed = parse_json_object(raw.content)
            try:
                structured = model_type.model_validate(parsed)
            except ValidationError as exc:
                # Pydantic messages/context can include clinical values. Only
                # structural error codes are safe for routine diagnostics.
                logger.info(
                    "LLM output schema validation failed (error_types=%s)",
                    sorted({item["type"] for item in exc.errors(include_input=False)}),
                )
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
                provider=raw.provider or (provider if isinstance(provider, str) else None),
                prompt_sha256=template,
            )
            log_llm_success(result, validation="ok")
            return structured, result
        except LlmNotConfiguredError as exc:
            log_llm_failure(
                request,
                model=model_name,
                latency_ms=(time.perf_counter() - started) * 1000,
                attempt=attempt + 1,
                retry_count=attempt,
                error_code=exc.error_code,
            )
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
                error_type=type(exc).__name__,
                retry_after=getattr(exc, "retry_after", None),
            )
            if attempt >= attempts - 1:
                raise
            if isinstance(exc, LlmUnavailableError | LlmRateLimitError):
                # Do not turn a long provider cooldown into an early retry or
                # an unbounded request. Keep the original attempt ceiling. A
                # rate limit is never retried immediately (that is rejected
                # again); a per-minute token window resets within a minute, so
                # its cooldown is honoured up to a longer, still bounded wait.
                hint = getattr(exc, "retry_after", 0)
                ceiling = (
                    _RATE_LIMIT_MAX_WAIT_SECONDS
                    if isinstance(exc, LlmRateLimitError)
                    else _UNAVAILABLE_MAX_WAIT_SECONDS
                )
                if hint > ceiling:
                    raise
                time.sleep(max(hint, 2 ** (attempt + 1) + uniform(0, 0.5)))
    assert last_error is not None
    raise last_error

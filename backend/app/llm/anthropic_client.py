"""Claude Messages API client behind the same ``LlmClient`` contract.

Uses ``httpx`` (already a backend dependency) against ``POST /v1/messages``.
Current Claude models reject ``temperature``, so it is never sent; depth is set
with ``output_config.effort``. Retries stay in
:func:`app.llm.structured.complete_structured`, exactly as for the
OpenAI-compatible client.
"""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import (
    LlmFatalProviderError,
    LlmProviderError,
    LlmRateLimitError,
    LlmSchemaError,
    LlmTimeoutError,
    LlmUnavailableError,
)
from app.core.observability import observed
from app.core.traffic import (
    ProviderInputTooLarge,
    TrafficControls,
    TrafficUnavailable,
    enabled,
    get_traffic_controls,
    provider_actor,
)
from app.llm.http_retry import optional_int, retry_after_seconds
from app.llm.types import LlmRequest, LlmResult, LlmUsage

ANTHROPIC_API_VERSION = "2026-10-21"
DEFAULT_EFFORT = "medium"
_TRANSIENT_STATUS = {408, 409, 425, 500, 502, 504}
_OVERLOADED_STATUS = {503, 529}


def claude_output_format(schema: dict[str, Any] | None) -> dict[str, Any] | None:
    """Structured-output format with closed objects, as Claude requires."""
    if schema is None:
        return None
    result = deepcopy(schema)

    def close_objects(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                close_objects(item)
        elif isinstance(node, dict):
            node.pop("default", None)
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            for child in node.values():
                close_objects(child)

    close_objects(result)
    return {"type": "json_schema", "schema": result}


class AnthropicLlmClient:
    """POST /v1/messages against the Claude API."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        effort: str = DEFAULT_EFFORT,
        http_client: httpx.Client | None = None,
        controls: TrafficControls | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model_name = model
        self.provider_name = "anthropic"
        self._timeout = timeout_seconds
        self._effort = effort
        self._http = http_client
        self._controls = controls
        self._settings = settings

    @property
    def timeout_seconds(self) -> float:
        return self._timeout

    @observed("llm.provider")
    def complete(self, request: LlmRequest) -> LlmResult:
        controls = self._resolve_controls()
        payload = self._payload(request, controls)
        response = self._send(payload, controls)
        _raise_for_status(response)
        content, usage, model = self._parse(response)
        return LlmResult(
            content=content,
            model=model,
            prompt_version=request.prompt_version,
            agent_name=request.agent_name,
            latency_ms=0.0,
            retry_count=0,
            usage=usage,
            workflow_id=request.workflow_id,
            case_id=request.case_id,
        )

    def _resolve_controls(self) -> TrafficControls | None:
        if self._controls is None and self._settings is not None and enabled(self._settings):
            self._controls = TrafficControls(self._settings)
        controls = self._controls or (get_traffic_controls() if self._settings is None else None)
        if controls is None and self._http is None:
            raise TrafficUnavailable()
        return controls

    def _payload(self, request: LlmRequest, controls: TrafficControls | None) -> dict[str, Any]:
        output_config: dict[str, Any] = {"effort": self._effort}
        output_format = claude_output_format(request.output_schema)
        if output_format is not None:
            output_config["format"] = output_format
        if controls is not None:
            size = len(request.system_prompt.encode("utf-8")) + len(
                request.user_prompt.encode("utf-8")
            )
            if output_format is not None:
                size += len(json.dumps(output_format, ensure_ascii=False).encode("utf-8"))
            if size > controls.settings.provider_max_input_bytes:
                raise ProviderInputTooLarge()
        return {
            "model": self.model_name,
            "max_tokens": controls.settings.provider_max_output_tokens
            if controls is not None
            else 4096,
            "system": request.system_prompt,
            "messages": [{"role": "user", "content": request.user_prompt}],
            "output_config": output_config,
        }

    def _send(self, payload: dict[str, Any], controls: TrafficControls | None) -> httpx.Response:
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": ANTHROPIC_API_VERSION,
            "content-type": "application/json",
        }
        url = f"{self._base_url}/v1/messages"
        owns_client = self._http is None
        client = self._http or httpx.Client(timeout=self._timeout)
        lease = None
        terminal = False
        try:
            if controls is not None:
                lease = controls.reserve_provider(provider_actor.get())
            try:
                response = client.post(url, json=payload, headers=headers, timeout=self._timeout)
                terminal = True
            except httpx.TimeoutException as exc:
                raise LlmTimeoutError() from exc
            except httpx.HTTPError as exc:
                raise LlmProviderError() from exc
        finally:
            try:
                if controls is not None and lease is not None:
                    controls.finish_provider(lease, terminal=terminal or _connection_never_opened())
            finally:
                if owns_client:
                    client.close()
        return response

    def _parse(self, response: httpx.Response) -> tuple[str, LlmUsage, str]:
        try:
            body = response.json()
        except (ValueError, RecursionError) as exc:
            raise LlmProviderError() from exc
        if not isinstance(body, dict):
            raise LlmProviderError()
        stop_reason = body.get("stop_reason")
        if stop_reason == "refusal":
            raise LlmFatalProviderError("The language model declined to generate this draft.")
        if stop_reason != "end_turn":
            # max_tokens and similar stops can still look like parseable JSON.
            raise LlmSchemaError("The language model did not finish the structured response.")
        blocks = body.get("content")
        if not isinstance(blocks, list):
            raise LlmProviderError()
        content = "".join(
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        )
        if not content.strip():
            raise LlmProviderError()
        model = body["model"] if isinstance(body.get("model"), str) else self.model_name
        return content, _usage(body), model


def _raise_for_status(response: httpx.Response) -> None:
    retry_after = retry_after_seconds(response.headers.get("retry-after"))
    if response.status_code == 429:
        raise LlmRateLimitError(retry_after=retry_after)
    if response.status_code in _OVERLOADED_STATUS:
        raise LlmUnavailableError(retry_after=retry_after)
    if response.status_code in _TRANSIENT_STATUS:
        raise LlmProviderError()
    if response.status_code >= 400:
        raise LlmFatalProviderError()


def _usage(body: dict[str, Any]) -> LlmUsage:
    usage_raw: dict[str, Any] = body["usage"] if isinstance(body.get("usage"), dict) else {}
    prompt_tokens = optional_int(usage_raw.get("input_tokens"))
    completion_tokens = optional_int(usage_raw.get("output_tokens"))
    total = (
        prompt_tokens + completion_tokens
        if prompt_tokens is not None and completion_tokens is not None
        else None
    )
    return LlmUsage(
        prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, total_tokens=total
    )


def _connection_never_opened() -> bool:
    """Whether the error in flight is a connection that was never established."""
    error: BaseException | None = sys.exc_info()[1]
    while error is not None:
        if isinstance(error, httpx.ConnectError | httpx.ConnectTimeout):
            return True
        error = error.__cause__
    return False

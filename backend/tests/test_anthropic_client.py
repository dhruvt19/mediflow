"""The Claude adapter sends a request current Claude models accept. No network.

The demo runs on ``claude-sonnet-5`` (28 Nov; it was ``claude-opus-5-5``). That
model, like every current Claude model, rejects sampling parameters and
fixed thinking budgets, so the adapter must never send ``temperature``,
``top_p``, ``top_k`` or ``budget_tokens``; depth is set only with
``output_config.effort``. These tests pin that request shape and the response
handling through an in-memory HTTP transport.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.core.exceptions import (
    LlmFatalProviderError,
    LlmRateLimitError,
    LlmSchemaError,
    LlmUnavailableError,
)
from app.llm.anthropic_client import ANTHROPIC_API_VERSION, AnthropicLlmClient
from app.llm.types import LlmRequest

MODEL = "claude-sonnet-5"
TEST_KEY = "test-key-not-a-real-credential"
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"summary": {"type": "string", "default": ""}},
}


def _request(schema: dict[str, Any] | None = SCHEMA) -> LlmRequest:
    return LlmRequest(
        agent_name="pre_visit_summary",
        prompt_version="pre_visit_summary.v3",
        system_prompt="system text",
        user_prompt="user text",
        output_schema=schema,
    )


def _reply(stop_reason: str = "end_turn", text: str = '{"summary": "ok"}') -> dict[str, Any]:
    return {
        "model": MODEL,
        "stop_reason": stop_reason,
        "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}],
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }


class _Recorder:
    """An in-memory provider: records each request, answers with a canned response."""

    def __init__(self, status: int = 200, body: dict[str, Any] | None = None) -> None:
        self.status = status
        self.body = body if body is not None else _reply()
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, json=self.body)

    def client(self) -> AnthropicLlmClient:
        return AnthropicLlmClient(
            base_url="https://api.anthropic.test/",
            api_key=TEST_KEY,
            model=MODEL,
            timeout_seconds=5.0,
            http_client=httpx.Client(transport=httpx.MockTransport(self)),
            settings=get_settings(),
        )

    @property
    def payload(self) -> dict[str, Any]:
        body: dict[str, Any] = json.loads(self.requests[-1].content)
        return body


def test_request_uses_the_configured_model_and_only_supported_controls() -> None:
    provider = _Recorder()

    provider.client().complete(_request())

    request = provider.requests[-1]
    payload = provider.payload
    assert request.url == "https://api.anthropic.test/v1/messages"
    assert request.headers["anthropic-version"] == ANTHROPIC_API_VERSION
    assert request.headers["x-api-key"] == TEST_KEY
    assert payload["model"] == MODEL
    assert payload["system"] == "system text"
    assert payload["messages"] == [{"role": "user", "content": "user text"}]
    assert payload["output_config"]["effort"] == "medium"
    # Rejected by current Claude models: never sent.
    for rejected in ("temperature", "top_p", "top_k", "thinking"):
        assert rejected not in payload


def test_structured_output_schema_is_closed_for_claude() -> None:
    provider = _Recorder()

    provider.client().complete(_request())

    output_format = provider.payload["output_config"]["format"]
    assert output_format["type"] == "json_schema"
    schema = output_format["schema"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["summary"]
    assert "default" not in schema["properties"]["summary"]


def test_without_a_schema_no_format_is_requested() -> None:
    provider = _Recorder()

    provider.client().complete(_request(schema=None))

    assert "format" not in provider.payload["output_config"]


def test_reply_text_usage_and_model_are_returned() -> None:
    result = _Recorder().client().complete(_request())

    assert result.content == '{"summary": "ok"}'
    assert result.model == MODEL
    assert (result.usage.prompt_tokens, result.usage.completion_tokens) == (120, 30)
    assert result.usage.total_tokens == 150


def test_refusal_is_a_fatal_provider_error() -> None:
    with pytest.raises(LlmFatalProviderError):
        _Recorder(body=_reply(stop_reason="refusal")).client().complete(_request())


def test_a_truncated_reply_is_a_schema_error_even_if_it_parses() -> None:
    with pytest.raises(LlmSchemaError):
        _Recorder(body=_reply(stop_reason="max_tokens")).client().complete(_request())


@pytest.mark.parametrize(
    ("status", "error"),
    [(429, LlmRateLimitError), (529, LlmUnavailableError), (400, LlmFatalProviderError)],
)
def test_http_status_maps_to_typed_errors(status: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        _Recorder(status=status, body={"type": "error"}).client().complete(_request())

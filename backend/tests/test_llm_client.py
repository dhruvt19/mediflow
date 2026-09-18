"""Phase 6 LLM provider abstraction tests. No network."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel, Field

from app.core.exceptions import (
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
    LlmRateLimitError,
    LlmSchemaError,
    LlmTimeoutError,
)
from app.llm.client import OpenAICompatibleLlmClient, UnconfiguredLlmClient
from app.llm.fake import FakeLlmClient
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V1, PROMPT_KNOWLEDGE_QUERY_V1
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest


class _Tiny(BaseModel):
    query: str = Field(min_length=3)


def _request() -> LlmRequest:
    return LlmRequest(
        agent_name="test",
        prompt_version=PROMPT_KNOWLEDGE_QUERY_V1,
        system_prompt="sys",
        user_prompt="user",
        workflow_id="wf-1",
    )


def test_fake_llm_returns_versioned_defaults() -> None:
    client = FakeLlmClient()
    result = client.complete(_request())
    assert result.prompt_version == PROMPT_KNOWLEDGE_QUERY_V1
    assert json.loads(result.content)["query"]
    assert result.model == "fake-llm"


def test_fake_llm_prompt_version_is_knowledge_query_v1() -> None:
    client = FakeLlmClient()
    client.complete(_request())
    assert client.calls[0].prompt_version == PROMPT_KNOWLEDGE_QUERY_V1


def test_unconfigured_client_fails_explicitly() -> None:
    client = UnconfiguredLlmClient(model_name="openai/gpt-oss-20b")
    with pytest.raises(LlmNotConfiguredError):
        client.complete(_request())


def test_openai_compatible_success_and_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        assert request.headers["authorization"] == "Bearer test-key"
        return httpx.Response(
            200,
            json={
                "model": "openai/gpt-oss-20b",
                "choices": [{"message": {"content": '{"query": "contact isolation"}'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
            },
        )

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport)
    client = OpenAICompatibleLlmClient(
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
        model="openai/gpt-oss-20b",
        timeout_seconds=5,
        http_client=http,
    )
    result = client.complete(_request())
    assert result.model == "openai/gpt-oss-20b"
    assert result.usage.total_tokens == 14
    http.close()


def test_openai_compatible_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timeout")

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = OpenAICompatibleLlmClient(
        base_url="https://example.invalid/v1",
        api_key="k",
        model="m",
        timeout_seconds=0.1,
        http_client=http,
    )
    with pytest.raises(LlmTimeoutError):
        client.complete(_request())
    http.close()


def test_openai_compatible_provider_failure() -> None:
    http = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(500, json={"error": "no"}))
    )
    client = OpenAICompatibleLlmClient(
        base_url="https://example.invalid/v1",
        api_key="k",
        model="m",
        timeout_seconds=1,
        http_client=http,
    )
    with pytest.raises(LlmProviderError):
        client.complete(_request())
    http.close()


def test_openai_compatible_auth_failure_is_not_retryable() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"error": "unauthorized"})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = OpenAICompatibleLlmClient(
        base_url="https://example.invalid/v1",
        api_key="k",
        model="m",
        timeout_seconds=1,
        http_client=http,
    )
    with pytest.raises(LlmFatalProviderError):
        complete_structured(client, _request(), _Tiny, max_attempts=3)
    assert calls["n"] == 1
    http.close()


def test_openai_compatible_rate_limit() -> None:
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429, json={})))
    client = OpenAICompatibleLlmClient(
        base_url="https://example.invalid/v1",
        api_key="k",
        model="m",
        timeout_seconds=1,
        http_client=http,
    )
    with pytest.raises(LlmRateLimitError):
        client.complete(_request())
    http.close()


def test_structured_retries_then_succeeds() -> None:
    client = FakeLlmClient(fail_times=2, failure=LlmTimeoutError())
    parsed, result = complete_structured(client, _request(), _Tiny)
    assert parsed.query
    assert result.retry_count == 2
    assert len(client.calls) == 3


def test_structured_retry_exhaustion() -> None:
    client = FakeLlmClient(fail_times=5, failure=LlmProviderError())
    with pytest.raises(LlmProviderError):
        complete_structured(client, _request(), _Tiny, max_attempts=3)
    assert len(client.calls) == 3


def test_malformed_json_retries_then_fails() -> None:
    client = FakeLlmClient()
    client.queue(PROMPT_KNOWLEDGE_QUERY_V1, "not-json", "still-bad", "nope")
    with pytest.raises(LlmSchemaError):
        complete_structured(client, _request(), _Tiny, max_attempts=3)
    assert len(client.calls) == 3


def test_schema_validation_failure() -> None:
    client = FakeLlmClient(responses={PROMPT_KNOWLEDGE_QUERY_V1: '{"query": "x"}'})
    with pytest.raises(LlmSchemaError):
        complete_structured(client, _request(), _Tiny, max_attempts=1)


def test_documentation_default_uses_prompt_version() -> None:
    client = FakeLlmClient()
    result = client.complete(
        LlmRequest(
            agent_name="documentation",
            prompt_version=PROMPT_DOCUMENTATION_DRAFT_V1,
            system_prompt="s",
            user_prompt="u",
        )
    )
    body = json.loads(result.content)
    assert body["document_type"] == "soap_note"
    assert result.prompt_version == PROMPT_DOCUMENTATION_DRAFT_V1

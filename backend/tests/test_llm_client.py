"""Phase 6 LLM provider abstraction tests. No network."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel, Field

from app.core.config import Environment, Settings
from app.core.exceptions import (
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
    LlmRateLimitError,
    LlmSchemaError,
    LlmTimeoutError,
)
from app.evaluation.live_llm import create_opt_in_llm_client
from app.evaluation.runner import manifest_from_settings
from app.llm.client import (
    OpenAICompatibleLlmClient,
    UnconfiguredLlmClient,
    application_version,
    create_llm_client,
)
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


_OPENCODE_BASE = "https://opencode.ai/zen/go/v1"
_OPENCODE_MODEL = "glm-5.3-flash"
_PLACEHOLDER_KEY = "placeholder-not-a-real-key"


def test_default_settings_remain_groq() -> None:
    settings = Settings(
        llm_provider="groq",
        llm_base_url="https://api.groq.com/openai/v1",
        llm_model="openai/gpt-oss-20b",
        llm_api_key="",
    )
    assert settings.llm_provider == "groq"
    assert settings.llm_base_url == "https://api.groq.com/openai/v1"
    assert settings.llm_model == "openai/gpt-oss-20b"
    assert settings.llm_api_key == ""
    manifest = manifest_from_settings(settings)
    assert manifest.llm_provider == "groq"
    assert manifest.llm_model == "openai/gpt-oss-20b"


def test_opencode_go_configuration_selects_glm_without_replacing_groq_defaults() -> None:
    selected = _opencode_settings()
    assert selected.llm_provider == "opencode"
    assert selected.llm_base_url == _OPENCODE_BASE
    assert selected.llm_model == _OPENCODE_MODEL
    assert selected.llm_api_key == _PLACEHOLDER_KEY
    manifest = manifest_from_settings(selected, live_llm=True)
    assert manifest.llm_provider == "opencode"
    assert manifest.llm_model == _OPENCODE_MODEL
    assert manifest.live_llm is True


def test_opencode_client_posts_chat_completions_and_does_not_log_the_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["model"] = json.loads(request.content.decode())["model"]
        return httpx.Response(
            200,
            json={
                "model": _OPENCODE_MODEL,
                "choices": [{"message": {"content": '{"query": "contact isolation"}'}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = OpenAICompatibleLlmClient(
        base_url=_OPENCODE_BASE,
        api_key=_PLACEHOLDER_KEY,
        model=_OPENCODE_MODEL,
        timeout_seconds=5,
        http_client=http,
    )
    with caplog.at_level("DEBUG"):
        result = client.complete(_request())
    http.close()
    assert seen["url"] == f"{_OPENCODE_BASE}/chat/completions"
    assert seen["model"] == _OPENCODE_MODEL
    assert result.model == _OPENCODE_MODEL
    assert _PLACEHOLDER_KEY not in caplog.text


def test_opencode_session_is_stable_and_groq_headers_stay_unchanged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "model": _OPENCODE_MODEL,
                "choices": [{"message": {"content": '{"query": "contact isolation"}'}}],
            },
        )

    http = httpx.Client(transport=httpx.MockTransport(handler))
    opencode = OpenAICompatibleLlmClient(
        base_url=_OPENCODE_BASE,
        api_key=_PLACEHOLDER_KEY,
        model=_OPENCODE_MODEL,
        timeout_seconds=5,
        http_client=http,
        opencode_routing=True,
    )
    first = _request()
    second = LlmRequest(
        agent_name="test",
        prompt_version=PROMPT_KNOWLEDGE_QUERY_V1,
        system_prompt="sys",
        user_prompt="again",
        workflow_id=first.workflow_id,
    )
    with caplog.at_level("DEBUG"):
        opencode.complete(first)
        opencode.complete(second)
    session = captured[0].headers["x-opencode-session"]
    assert session == captured[1].headers["x-opencode-session"]
    assert captured[0].headers["user-agent"] == f"MediFlow/{application_version()}"
    assert application_version() == "0.1.0"
    other = OpenAICompatibleLlmClient(
        base_url=_OPENCODE_BASE,
        api_key=_PLACEHOLDER_KEY,
        model=_OPENCODE_MODEL,
        timeout_seconds=5,
        http_client=http,
        opencode_routing=True,
    )
    other.complete(_request())
    assert captured[2].headers["x-opencode-session"] != session
    groq = OpenAICompatibleLlmClient(
        base_url="https://api.groq.com/openai/v1",
        api_key=_PLACEHOLDER_KEY,
        model="openai/gpt-oss-20b",
        timeout_seconds=5,
        http_client=http,
    )
    groq.complete(_request())
    assert "x-opencode-session" not in groq_headers(captured[3])
    assert not captured[3].headers["user-agent"].startswith("MediFlow/")
    assert _PLACEHOLDER_KEY not in caplog.text
    http.close()


def groq_headers(request: httpx.Request) -> dict[str, str]:
    return {key.lower(): value for key, value in request.headers.items()}


def test_factory_uses_opencode_settings_and_test_env_stays_on_fake() -> None:
    live = create_llm_client(_opencode_settings(app_env=Environment.DEVELOPMENT))
    assert isinstance(live, OpenAICompatibleLlmClient)
    assert live.model_name == _OPENCODE_MODEL
    assert live._base_url == _OPENCODE_BASE
    fake = create_llm_client(_opencode_settings(app_env=Environment.TEST))
    assert isinstance(fake, FakeLlmClient)
    assert fake.model_name == _OPENCODE_MODEL
    opted = create_opt_in_llm_client(
        _opencode_settings(app_env=Environment.TEST, llm_live_tests=True)
    )
    assert isinstance(opted, OpenAICompatibleLlmClient)
    assert not isinstance(opted, FakeLlmClient)
    assert opted.model_name == _OPENCODE_MODEL
    assert opted._base_url == _OPENCODE_BASE
    assert opted._opencode_routing is True
    assert live._opencode_routing is True


def _opencode_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "llm_provider": "opencode",
        "llm_base_url": _OPENCODE_BASE,
        "llm_model": _OPENCODE_MODEL,
        "llm_api_key": _PLACEHOLDER_KEY,
        "llm_live_tests": False,
    }
    values.update(overrides)
    return Settings(**values)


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

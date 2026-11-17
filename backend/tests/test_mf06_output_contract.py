"""Strict Groq output and terminal-response regressions without live dispatch."""

from __future__ import annotations

import json
from copy import deepcopy

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import LlmFatalProviderError, LlmSchemaError
from app.core.traffic import ProviderInputTooLarge, TrafficControls
from app.llm.client import OpenAICompatibleLlmClient
from app.llm.output_contract import groq_response_format
from app.llm.schemas import DocumentationDraftOutput
from app.llm.structured import complete_structured
from app.services.documentation_agent import build_documentation_request

MODEL = "openai/gpt-oss-120b"
BASE_URL = "https://api.groq.com/openai/v1"


def test_strict_wire_contract_is_closed_required_and_keeps_validation_bounds() -> None:
    schema = DocumentationDraftOutput.model_json_schema()
    original = deepcopy(schema)
    wire = groq_response_format(schema, base_url=BASE_URL, model=MODEL)
    assert wire is not None and wire["json_schema"]["strict"] is True
    assert schema == original
    strict = wire["json_schema"]["schema"]
    assert strict["required"] == list(strict["properties"])
    assert strict["additionalProperties"] is False
    for definition in strict["$defs"].values():
        if definition.get("type") == "object":
            assert definition["required"] == list(definition["properties"])
            assert definition["additionalProperties"] is False
    fact = strict["$defs"]["ClaimedFactOutput"]["properties"]
    assert {"type": "null"} in fact["source_id"]["anyOf"]
    assert fact["value"]["maxLength"] == 500
    assert strict["properties"]["sections"]["minItems"] == 1


@pytest.mark.parametrize(
    "url,model",
    [
        (BASE_URL, "other-model"),
        ("https://other.invalid/v1", MODEL),
        ("http://api.groq.com/openai/v1", MODEL),
    ],
)
def test_unsupported_destinations_do_not_receive_groq_only_parameters(url, model) -> None:
    assert groq_response_format({}, base_url=url, model=model) is None


def exercise(choice, *, controls=None, attempts=1):
    payloads = []

    def respond(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"model": MODEL, "choices": [choice]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        client = OpenAICompatibleLlmClient(
            base_url=BASE_URL,
            api_key="synthetic-test-key",
            model=MODEL,
            timeout_seconds=1,
            http_client=http,
            settings=Settings(_env_file=None, app_env="test", traffic_controls_enabled=False),
            controls=controls,
        )
        result = complete_structured(
            client, build_documentation_request({}), DocumentationDraftOutput, max_attempts=attempts
        )
    return result, payloads


def good_choice():
    return {
        "finish_reason": "stop",
        "message": {
            "content": json.dumps({"sections": [{"name": "subjective", "provenance": "unknown"}]})
        },
    }


def test_documentation_contract_reaches_the_real_adapter_and_unknown_usage_stays_unknown() -> None:
    (_, result), payloads = exercise(good_choice())
    assert payloads[0]["response_format"]["json_schema"]["strict"] is True
    assert result.usage.total_tokens is None
    assert result.usage.prompt_tokens is None
    assert result.usage.completion_tokens is None


@pytest.mark.parametrize("reason", ["length", "content_filter", "tool_calls", "unknown"])
def test_parseable_but_incomplete_output_is_rejected(reason) -> None:
    choice = good_choice()
    choice["finish_reason"] = reason
    with pytest.raises(LlmSchemaError):
        exercise(choice)


def test_strict_response_without_finish_status_is_rejected() -> None:
    choice = good_choice()
    del choice["finish_reason"]
    with pytest.raises(LlmSchemaError):
        exercise(choice)


def test_refusal_is_not_silently_retried_as_a_schema_error() -> None:
    with pytest.raises(LlmFatalProviderError) as caught:
        exercise(
            {"finish_reason": "stop", "message": {"refusal": "PRIVATE", "content": None}},
            attempts=3,
        )
    assert "PRIVATE" not in caught.value.message


def test_refusal_without_content_is_also_non_retryable() -> None:
    with pytest.raises(LlmFatalProviderError):
        exercise({"finish_reason": "stop", "message": {"refusal": "PRIVATE"}}, attempts=3)


def test_live_client_refuses_unknown_lease_without_changing_quota_or_calling_http(
    tmp_path, monkeypatch
) -> None:
    from app.core.traffic import TrafficUnavailable
    from app.evaluation.live_llm import create_opt_in_llm_client

    settings = Settings(
        _env_file=None,
        app_env="test",
        llm_live_tests=True,
        llm_api_key="synthetic-test-key",
        traffic_controls_enabled=True,
        traffic_store_path=str(tmp_path / "quota.sqlite3"),
        traffic_key_secret="synthetic-only-control-key-" * 4,
        provider_user_concurrency=3,
    )
    controls = TrafficControls(settings, initialize=True)
    lease = controls.reserve_provider("operator")
    controls.finish_provider(lease, terminal=False)
    with controls.transaction() as db:
        before = (
            list(db.execute("SELECT * FROM leases")),
            list(db.execute("SELECT * FROM counters")),
        )

    def forbidden(*args, **kwargs):
        raise AssertionError("Provider client constructed before readiness")

    monkeypatch.setattr("app.evaluation.live_llm.OpenAICompatibleLlmClient", forbidden)
    with pytest.raises(TrafficUnavailable):
        create_opt_in_llm_client(settings)
    with controls.transaction() as db:
        after = list(db.execute("SELECT * FROM leases")), list(db.execute("SELECT * FROM counters"))
    assert after == before


def test_schema_bytes_are_bounded_before_a_lease_or_http_call(tmp_path) -> None:
    request = build_documentation_request({})
    prompt_size = len(request.system_prompt.encode()) + len(request.user_prompt.encode())
    settings = Settings(
        _env_file=None,
        app_env="test",
        traffic_controls_enabled=True,
        traffic_store_path=str(tmp_path / "quota.sqlite3"),
        traffic_key_secret="synthetic-only-control-key-" * 4,
        provider_max_input_bytes=prompt_size,
    )
    controls = TrafficControls(settings, initialize=True)
    with pytest.raises(ProviderInputTooLarge):
        exercise(good_choice(), controls=controls)
    with controls.transaction() as db:
        assert db.execute("SELECT count(*) FROM counters").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM leases").fetchone()[0] == 0


def test_rejected_complete_response_releases_only_its_isolated_lease(tmp_path) -> None:
    controls = TrafficControls(
        Settings(
            _env_file=None,
            app_env="test",
            traffic_controls_enabled=True,
            traffic_store_path=str(tmp_path / "quota.sqlite3"),
            traffic_key_secret="synthetic-only-control-key-" * 4,
        ),
        initialize=True,
    )
    choice = good_choice()
    choice["finish_reason"] = "length"
    with pytest.raises(LlmSchemaError):
        exercise(choice, controls=controls, attempts=3)
    with controls.transaction() as db:
        assert db.execute("SELECT count(*) FROM leases").fetchone()[0] == 0
        assert db.execute("SELECT sum(used) FROM counters").fetchone()[0] == 6

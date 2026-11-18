"""Workstream A: LLM execution observability.

These tests assert log *content* only. Nothing here may change request
construction, retry behaviour, timeout, provider, model, or evaluation
semantics.
"""

from __future__ import annotations

import logging

import pytest

from app.core.logging import configure_logging
from app.llm.observability import UNAVAILABLE, log_llm_failure, log_llm_success
from app.llm.types import LlmRequest, LlmResult, LlmUsage


def _request(case_id: str | None = "case-42") -> LlmRequest:
    return LlmRequest(
        agent_name="documentation",
        prompt_version="documentation_draft.v1",
        system_prompt="system",
        user_prompt="user",
        workflow_id="eval-workflow",
        case_id=case_id,
    )


def _capture(caplog: pytest.LogCapFixture, fn, level=logging.INFO) -> str:
    with caplog.at_level(level):
        fn()
    return caplog.text


def test_failure_log_carries_case_id_attempt_and_retry_count(caplog) -> None:
    text = _capture(
        caplog,
        lambda: log_llm_failure(
            _request("halluc-conflict"),
            model="glm-5.3-flash",
            latency_ms=62062.2,
            attempt=3,
            retry_count=2,
            error_code="llm_timeout",
        ),
        level=logging.WARNING,
    )
    assert "case_id=halluc-conflict" in text
    assert "attempt=3" in text
    assert "retry_count=2" in text
    assert "error_code=llm_timeout" in text


def test_failure_log_marks_token_usage_unavailable_when_no_response(caplog) -> None:
    text = _capture(
        caplog,
        lambda: log_llm_failure(
            _request(),
            model="glm-5.3-flash",
            latency_ms=31000.0,
            attempt=1,
            retry_count=0,
            error_code="llm_timeout",
        ),
        level=logging.WARNING,
    )
    assert f"prompt_tokens={UNAVAILABLE}" in text
    assert f"completion_tokens={UNAVAILABLE}" in text
    assert f"total_tokens={UNAVAILABLE}" in text


def test_failure_log_never_estimates_a_token_count(caplog) -> None:
    text = _capture(
        caplog,
        lambda: log_llm_failure(
            _request(),
            model="m",
            latency_ms=1.0,
            attempt=1,
            retry_count=0,
            error_code="llm_timeout",
        ),
        level=logging.WARNING,
    )
    assert "prompt_tokens=0" not in text
    assert "prompt_tokens=unavailable" in text


def test_success_log_carries_case_id_attempt_and_returned_usage(caplog) -> None:
    result = LlmResult(
        content="{}",
        model="glm-5.3-flash",
        prompt_version="documentation_draft.v1",
        agent_name="documentation",
        latency_ms=4200.5,
        retry_count=1,
        usage=LlmUsage(prompt_tokens=1200, completion_tokens=340, total_tokens=1540),
        workflow_id="eval-workflow",
        case_id="halluc-allergy",
    )
    text = _capture(caplog, lambda: log_llm_success(result))
    assert "case_id=halluc-allergy" in text
    assert "attempt=2" in text  # 1-based
    assert "retry_count=1" in text  # 0-based
    assert "prompt_tokens=1200" in text
    assert "completion_tokens=340" in text
    assert "total_tokens=1540" in text


def test_success_log_marks_usage_unavailable_when_provider_returned_none(caplog) -> None:
    result = LlmResult(
        content="{}",
        model="glm-5.3-flash",
        prompt_version="documentation_draft.v1",
        agent_name="documentation",
        latency_ms=10.0,
        retry_count=0,
        usage=LlmUsage(),
        workflow_id="eval-workflow",
        case_id="c1",
    )
    text = _capture(caplog, lambda: log_llm_success(result))
    assert f"prompt_tokens={UNAVAILABLE}" in text
    assert f"completion_tokens={UNAVAILABLE}" in text


def test_case_id_is_never_sent_to_the_provider() -> None:
    """Observational metadata must not leak into the wire payload."""

    from app.llm.client import OpenAICompatibleLlmClient

    seen: dict[str, object] = {}

    class _Http:
        def post(self, url, json=None, headers=None, timeout=None):  # noqa: ANN001
            seen["json"] = json
            seen["headers"] = headers

            class _R:
                status_code = 200

                def json(self):
                    return {"choices": [{"message": {"content": "{}"}}], "model": "m"}

            return _R()

        def close(self):
            return None

    client = OpenAICompatibleLlmClient(
        base_url="https://example.invalid/v1",
        api_key="k",
        model="m",
        timeout_seconds=5,
        temperature=0.0,
        http_client=_Http(),
    )
    client.complete(_request("halluc-lab"))
    payload = seen["json"]
    assert set(payload) == {"model", "messages", "temperature"}
    assert "case_id" not in str(payload)


def test_workflow_state_carries_case_id_into_the_request() -> None:
    from app.evaluation.datasets.loader import load_dataset
    from app.evaluation.evaluators.documentation import workflow_state_from_case
    from app.evaluation.paths import dataset_path
    from app.services.documentation_agent import build_documentation_request

    case = next(c for c in load_dataset(dataset_path()).cases if c.case_id == "halluc-allergy")
    state = workflow_state_from_case(case)
    assert state["case_id"] == "halluc-allergy"
    request = build_documentation_request(state)
    assert request.case_id == "halluc-allergy"
    assert request.prompt_version.startswith("documentation_")


def test_configure_logging_is_idempotent() -> None:
    root = logging.getLogger()
    before = len(root.handlers)
    configure_logging("INFO")
    after_once = len(root.handlers)
    configure_logging("INFO")
    configure_logging("INFO")
    after_thrice = len(root.handlers)
    # Repeat calls never install additional handlers.
    assert after_thrice == after_once
    assert after_once <= before + 1


def test_request_result_dataclasses_stay_immutable() -> None:
    from dataclasses import FrozenInstanceError

    req = _request()
    with pytest.raises(FrozenInstanceError):
        req.case_id = "other"  # type: ignore[misc]

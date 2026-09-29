"""Workstream B: provider latency probe.

The probe measures; it never evaluates. These tests assert measurement
behaviour and classification only - no metric, no aggregate, no baseline.
"""

from __future__ import annotations

import time

import pytest
from pydantic import BaseModel

from app.core.exceptions import (
    LlmFatalProviderError,
    LlmRateLimitError,
    LlmSchemaError,
    LlmTimeoutError,
)
from app.evaluation.latency_probe import (
    DEFAULT_PROBE_CASES,
    ProbeTarget,
    probe_targets,
    run_latency_probe,
)
from app.llm.types import LlmRequest, LlmResult, LlmUsage


class _Tiny(BaseModel):
    value: str = ""


class _StubClient:
    """Minimal client: records calls, returns or raises on demand."""

    model_name = "glm-5.3-flash"

    def __init__(self, *, result: LlmResult | None = None, error: BaseException | None = None):
        self._result = result
        self._error = error
        self.calls: list[LlmRequest] = []

    def complete(self, request: LlmRequest) -> LlmResult:
        self.calls.append(request)
        if self._error is not None:
            raise self._error
        assert self._result is not None
        return self._result


def _result(usage: LlmUsage | None = None) -> LlmResult:
    return LlmResult(
        content='{"value": "x"}',
        model="glm-5.3-flash",
        prompt_version="documentation_draft.v1",
        agent_name="documentation",
        latency_ms=1234.0,
        retry_count=0,
        usage=usage or LlmUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        workflow_id="eval-workflow",
        case_id="p1",
    )


def _target(probe_id: str = "p1") -> ProbeTarget:
    return ProbeTarget(
        probe_id=probe_id,
        category="hallucination",
        source=f"dataset:{probe_id}",
        prompt_version="documentation_draft.v1",
        system_prompt="S" * 10,
        user_prompt="U" * 20,
    )


def test_probe_targets_use_the_production_prompt_path() -> None:
    from app.evaluation.datasets.loader import load_dataset
    from app.evaluation.paths import dataset_path

    cases = {c.case_id: c for c in load_dataset(dataset_path()).cases}
    targets = probe_targets([cases[name] for name in DEFAULT_PROBE_CASES])
    assert len(targets) == len(DEFAULT_PROBE_CASES)
    for target in targets:
        assert target.prompt_version.startswith("documentation_")
        assert target.system_prompt
        assert target.user_prompt
        assert target.prompt_size_chars == len(target.system_prompt) + len(target.user_prompt)


def test_prompt_size_is_deterministic() -> None:
    assert _target().prompt_size_chars == 30
    assert _target().prompt_size_chars == _target().prompt_size_chars


def test_success_is_recorded_with_latency_and_returned_usage() -> None:
    client = _StubClient(result=_result())
    report = run_latency_probe([_target()], client=client, model_type=_Tiny)
    record = report.records[0]
    assert record.outcome == "success"
    assert record.latency_ms is not None and record.latency_ms >= 0
    assert record.attempt == 1
    assert record.prompt_tokens == 10
    assert record.completion_tokens == 5
    assert record.error_code is None


def test_timeout_is_classified_as_timeout_and_never_as_throttling() -> None:
    client = _StubClient(error=LlmTimeoutError())
    report = run_latency_probe([_target()], client=client, model_type=_Tiny)
    record = report.records[0]
    assert record.outcome == "timeout"
    assert record.timed_out is True
    assert record.error_code == "llm_timeout"
    assert record.prompt_tokens is None
    assert record.completion_tokens is None


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (LlmRateLimitError(), "rate_limit"),
        (LlmFatalProviderError(), "provider_error"),
        (LlmSchemaError(), "schema_error"),
    ],
)
def test_error_classification_is_by_raised_type(error, expected: str) -> None:
    client = _StubClient(error=error)
    report = run_latency_probe([_target()], client=client, model_type=_Tiny)
    assert report.records[0].outcome == expected


def test_each_request_is_measured_independently_and_sequentially() -> None:
    client = _StubClient(result=_result())
    targets = [_target("p1"), _target("p2"), _target("p3")]
    report = run_latency_probe(targets, client=client, model_type=_Tiny)
    assert len(report.records) == 3
    assert [r.probe_id for r in report.records] == ["p1", "p2", "p3"]
    assert len(client.calls) == 3
    # One attempt per request: the probe measures the ceiling, not the retry.
    assert all(r.attempt == 1 for r in report.records)


def test_probe_makes_exactly_one_attempt_per_request() -> None:
    client = _StubClient(error=LlmTimeoutError())
    run_latency_probe([_target()], client=client, model_type=_Tiny)
    assert len(client.calls) == 1


def test_probe_carries_case_id_for_log_attribution() -> None:
    client = _StubClient(result=_result())
    run_latency_probe([_target("halluc-lab")], client=client, model_type=_Tiny)
    assert client.calls[0].case_id == "halluc-lab"


def test_probe_report_exposes_no_evaluation_metric() -> None:
    client = _StubClient(result=_result())
    report = run_latency_probe([_target()], client=client, model_type=_Tiny)
    payload = report.as_dict()
    assert "metrics" not in payload
    assert "gate" not in payload
    assert set(payload) == {"record_count", "success_count", "timeout_count", "records"}


def test_probe_report_partitions_successes_and_timeouts() -> None:
    class _Alternating(_StubClient):
        def __init__(self):
            super().__init__(result=_result())
            self._n = 0

        def complete(self, request):  # noqa: ANN001
            self._n += 1
            if self._n % 2:
                raise LlmTimeoutError()
            return _result()

    report = run_latency_probe(
        [_target("a"), _target("b"), _target("c"), _target("d")],
        client=_Alternating(),
        model_type=_Tiny,
    )
    assert len(report.timeouts) == 2
    assert len(report.successes) == 2


def test_probe_latency_is_wall_clock_and_measured_per_request() -> None:
    class _Slow(_StubClient):
        def complete(self, request):  # noqa: ANN001
            time.sleep(0.05)
            return _result()

    report = run_latency_probe([_target()], client=_Slow(), model_type=_Tiny)
    assert report.records[0].latency_ms is not None
    assert report.records[0].latency_ms >= 50

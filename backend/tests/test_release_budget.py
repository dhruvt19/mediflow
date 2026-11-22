"""Provider-free verification of live-run caps; these fixtures never call a provider."""

from unittest.mock import Mock

import pytest

from app.core.exceptions import LlmTimeoutError
from app.llm.types import LlmRequest, LlmResult, LlmUsage
from phase12_e2e.release_budget import BudgetedReleaseClient, ReleaseBudgetExceeded, ReleaseLimits


def request() -> LlmRequest:
    return LlmRequest(
        agent_name="test", prompt_version="test", system_prompt="test", user_prompt="test"
    )


def client() -> Mock:
    inner = Mock(model_name="test-only")
    inner.complete.return_value = LlmResult(
        content="{}",
        model="test-only",
        prompt_version="test",
        agent_name="test",
        latency_ms=1,
        retry_count=0,
        usage=LlmUsage(4, 2, 6),
    )
    return inner


def test_timeout_reservation_is_retained_and_retry_cap_stops_dispatch() -> None:
    inner = client()
    inner.complete.side_effect = LlmTimeoutError()
    bounded = BudgetedReleaseClient(inner, ReleaseLimits(model="test-only", attempts=1))
    with pytest.raises(LlmTimeoutError):
        bounded.complete(request())
    reserved = bounded.microusd_reserved
    assert reserved > 0
    with pytest.raises(ReleaseBudgetExceeded):
        bounded.complete(request())
    assert bounded.microusd_reserved == reserved
    assert inner.complete.call_count == 1


@pytest.mark.parametrize(
    "limits", [{"prompt_bytes": 1}, {"cost_microusd": 1}, {"reserved_tokens": 1}]
)
def test_each_cap_rejects_before_delegate_dispatch(limits: dict[str, int]) -> None:
    inner = client()
    bounded = BudgetedReleaseClient(inner, ReleaseLimits(model="test-only", **limits))
    with pytest.raises(ReleaseBudgetExceeded):
        bounded.complete(request())
    inner.complete.assert_not_called()
    assert bounded.records == []


def test_deadline_refuses_before_dispatch_and_success_retains_reserved_cost() -> None:
    inner = client()
    expired = BudgetedReleaseClient(
        inner, ReleaseLimits(model="test-only"), clock=Mock(side_effect=[0, 1801])
    )
    with pytest.raises(ReleaseBudgetExceeded):
        expired.complete(request())
    inner.complete.assert_not_called()
    bounded = BudgetedReleaseClient(inner, ReleaseLimits(model="test-only"))
    assert bounded.complete(request()).content == "{}"
    assert bounded.microusd_reserved > 0
    assert bounded.records[0]["outcome"] == "response_received"

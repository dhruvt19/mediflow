"""Prove release restarts, races and failures cannot restore spent allowance."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.llm.types import LlmRequest, LlmResult, LlmUsage
from phase12_e2e.release_budget import BudgetedReleaseClient, ReleaseLimits
from phase12_e2e.release_ledger import ReleaseBudgetLedger, ReleaseLedgerRejected


def test_restart_preserves_failed_attempt_charges(tmp_path: Path) -> None:
    limits = ReleaseLimits(model="unit-test-only", attempts=2)
    path = tmp_path / "budget.sqlite3"
    original = ReleaseBudgetLedger(path, limits, "approved-unit-test-account")
    original.reserve("case-1", 100, 10)
    restarted = ReleaseBudgetLedger(path, limits, "approved-unit-test-account")
    restarted.reserve("case-2", 100, 10)
    with pytest.raises(ReleaseLedgerRejected):
        restarted.reserve("case-3", 100, 10)
    assert restarted.summary() == {
        "attempts": 2,
        "reserved_tokens": 200,
        "reserved_microusd": 20,
    }


def test_racing_workers_cannot_exceed_the_shared_cap(tmp_path: Path) -> None:
    ledger = ReleaseBudgetLedger(
        tmp_path / "budget.sqlite3", ReleaseLimits(model="unit-test-only", attempts=3), "test"
    )

    def attempt(index: int) -> bool:
        try:
            ledger.reserve(f"case-{index}", 100, 10)
        except ReleaseLedgerRejected:
            return False
        return True

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(12))) == 3
    assert ledger.summary()["attempts"] == 3


def test_restart_does_not_restart_deadline_or_allow_clock_rollback(tmp_path: Path) -> None:
    path = tmp_path / "budget.sqlite3"
    limits = ReleaseLimits(model="unit-test-only")
    first = ReleaseBudgetLedger(path, limits, "test", clock=lambda: 100)
    first.reserve("case-1", 100, 10)
    for timestamp in (99, 1900):
        restarted = ReleaseBudgetLedger(path, limits, "test", clock=lambda now=timestamp: now)
        with pytest.raises(ReleaseLedgerRejected):
            restarted.reserve("case-2", 100, 10)
    assert first.summary()["attempts"] == 1


@pytest.mark.parametrize("changed", ["account", "model"])
def test_account_or_model_rebinding_is_refused(tmp_path: Path, changed: str) -> None:
    path = tmp_path / "budget.sqlite3"
    limits = ReleaseLimits(model="unit-test-only")
    original = ReleaseBudgetLedger(path, limits, "test")
    original.reserve("case-1", 100, 10)
    with pytest.raises(ReleaseLedgerRejected):
        ReleaseBudgetLedger(
            path,
            ReleaseLimits(model="different-test-model") if changed == "model" else limits,
            "different-account" if changed == "account" else "test",
        )
    assert original.summary()["attempts"] == 1


def test_recreated_client_refuses_before_a_second_dispatch(tmp_path: Path) -> None:
    limits = ReleaseLimits(model="unit-test-only", attempts=1)
    path = tmp_path / "budget.sqlite3"
    inner = Mock(model_name="unit-test-only")
    inner.complete.return_value = LlmResult(
        content="{}",
        model="unit-test-only",
        prompt_version="test",
        agent_name="test",
        latency_ms=1,
        retry_count=0,
        usage=LlmUsage(1, 1, 2),
    )
    request = LlmRequest(
        agent_name="test", prompt_version="test", system_prompt="test", user_prompt="test"
    )
    for index in range(2):
        bounded = BudgetedReleaseClient(
            inner, limits, ledger=ReleaseBudgetLedger(path, limits, "test")
        )
        if index == 0:
            bounded.complete(request)
        else:
            with pytest.raises(ReleaseLedgerRejected):
                bounded.complete(request)
    assert inner.complete.call_count == 1


def test_malformed_existing_accounting_is_never_reinitialized(tmp_path: Path) -> None:
    path = tmp_path / "budget.sqlite3"
    original = b"retained invalid accounting evidence"
    path.write_bytes(original)
    with pytest.raises(ReleaseLedgerRejected):
        ReleaseBudgetLedger(path, ReleaseLimits(model="unit-test-only"), "test")
    assert path.read_bytes() == original

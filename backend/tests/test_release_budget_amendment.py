"""Explicit test-only policy amendments preserve every old charge and uncertainty."""

import json
import sqlite3
from pathlib import Path

import pytest

from phase12_e2e.release_authorization import (
    PREVIOUS_APPROVAL_NONCE,
    RELEASE_MODEL,
    SUPPLEMENTAL_CARRY,
    ReleaseAuthorizationRejected,
    limits_from_approval,
)
from phase12_e2e.release_ledger import ReleaseBudgetLedger, ReleaseLedgerRejected
from phase12_e2e.release_limits import ReleaseLimits


def amended_payload() -> dict[str, object]:
    """Synthetic verifier input only; never creates a real signed owner decision."""
    return {
        "nonce": "f" * 32,
        "amendment": {
            "kind": "supplemental-window-cumulative-90",
            "owner_approval_sha256": "a" * 64,
            "carry_forward": dict(SUPPLEMENTAL_CARRY),
            "previous_nonce": PREVIOUS_APPROVAL_NONCE,
            "dataset_version": "1.5.0",
        },
    }


def seed_completed_window(path: Path, *, uncertain: bool = False) -> None:
    ledger = ReleaseBudgetLedger(
        path, ReleaseLimits(model=RELEASE_MODEL), "test-account", clock=lambda: 100
    )
    for index in range(18):
        reservation = ledger.reserve(
            "synthetic", 12606 if index < 17 else 12610, 3734 if index < 17 else 3745
        )
        if not (uncertain and index == 17):
            ledger.received(reservation)
    assert ledger.summary() == SUPPLEMENTAL_CARRY


def test_changed_cap_without_explicit_verified_amendment_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "budget.sqlite3"
    seed_completed_window(path)
    with pytest.raises(ReleaseLedgerRejected, match="changed"):
        ReleaseBudgetLedger(path, ReleaseLimits(model=RELEASE_MODEL, attempts=90), "test-account")


def test_approved_window_carries_all_charges_and_cannot_be_renewed_twice(tmp_path: Path) -> None:
    path = tmp_path / "budget.sqlite3"
    seed_completed_window(path)
    now = [10000.0]
    payload = amended_payload()
    limits = limits_from_approval(payload)
    ledger = ReleaseBudgetLedger(
        path, limits, "test-account", clock=lambda: now[0], verified_amendment=payload
    )
    assert ledger.summary() == SUPPLEMENTAL_CARRY
    ledger.received(ledger.reserve("new", 100, 10))
    assert ledger.summary()["attempts"] == 19
    with sqlite3.connect(path) as connection:
        history = connection.execute("SELECT original_state FROM policy_amendments").fetchall()
    assert len(history) == 1 and json.loads(history[0][0])[1:] == [100.0, 18, 226912, 67223]
    now[0] += 1801
    reopened = ReleaseBudgetLedger(
        path, limits, "test-account", clock=lambda: now[0], verified_amendment=payload
    )
    with pytest.raises(ReleaseLedgerRejected, match="exhausted"):
        reopened.reserve("late", 100, 10)


def test_unknown_attempt_prevents_even_a_verified_amendment(tmp_path: Path) -> None:
    path = tmp_path / "budget.sqlite3"
    seed_completed_window(path, uncertain=True)
    payload = amended_payload()
    with pytest.raises(ReleaseLedgerRejected, match="uncertain"):
        ReleaseBudgetLedger(
            path, limits_from_approval(payload), "test-account", verified_amendment=payload
        )


def test_amendment_cannot_create_a_replacement_store(tmp_path: Path) -> None:
    path = tmp_path / "missing.sqlite3"
    payload = amended_payload()
    with pytest.raises(ReleaseLedgerRejected, match="retained"):
        ReleaseBudgetLedger(
            path, limits_from_approval(payload), "test-account", verified_amendment=payload
        )
    assert not path.exists()


def test_changed_carry_forward_is_not_an_authorized_policy() -> None:
    payload = amended_payload()
    payload["amendment"]["carry_forward"] = {"attempts": 0}
    with pytest.raises(ReleaseAuthorizationRejected):
        limits_from_approval(payload)

"""Stage 1 accounting invariants on independently owned temporary SQLite stores."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.core.traffic import TerminalEvidence, TrafficControls, TrafficRejected
from tests.test_traffic_controls import counts, fresh_controls, settings


def proof(character: str = "a") -> TerminalEvidence:
    return TerminalEvidence(
        character * 64, "synthetic-provider-request", "completed", "test-operator"
    )


def test_missing_evidence_never_reconciles_and_ttl_only_frees_capacity(tmp_path: Path) -> None:
    control = fresh_controls(settings(tmp_path / "quota", provider_concurrency=1))
    lease = control.reserve_provider("actor")
    with pytest.raises(TrafficRejected):
        control.reserve_provider("another")
    control.clock = lambda: 90000
    before = counts(control)
    with pytest.raises(ValueError):
        control.reconcile(lease, provider_confirmed_terminal=True)
    assert counts(control) == before
    # AUD-004: after its window the lease stops holding the slot, but it is not
    # reconciled, deleted or refunded by time alone.
    assert control.status()[0]["lease_id"] == lease
    assert control.reserve_provider("another")
    with pytest.raises(TrafficRejected):
        control.reserve_provider("third")


def test_reconciliation_archives_original_and_preserves_all_counters(tmp_path: Path) -> None:
    control = fresh_controls(settings(tmp_path / "quota"))
    lease = control.reserve_provider("actor")
    other = control.reserve_provider("another")
    control.finish_provider(lease, terminal=False)
    with sqlite3.connect(control.path) as db:
        original = db.execute(
            "SELECT subject,expires,uncertain FROM leases WHERE id=?", (lease,)
        ).fetchone()
        counters = db.execute("SELECT * FROM counters ORDER BY key,end").fetchall()
    assert control.reconcile(lease, provider_confirmed_terminal=True, evidence=proof())
    assert not control.reconcile(lease, provider_confirmed_terminal=True, evidence=proof())
    with sqlite3.connect(control.path) as db:
        assert (
            db.execute(
                "SELECT subject,expires,uncertain FROM reconciliation_audit WHERE lease_id=?",
                (lease,),
            ).fetchone()
            == original
        )
        assert db.execute("SELECT * FROM counters ORDER BY key,end").fetchall() == counters
        assert db.execute("SELECT id FROM leases").fetchall() == [(other,)]
        assert db.execute("SELECT count(*) FROM reconciliation_audit").fetchone()[0] == 1
    with pytest.raises(ValueError, match="Conflicting"):
        control.reconcile(lease, provider_confirmed_terminal=True, evidence=proof("b"))


def test_status_is_read_only_and_never_prunes_expired_counters(tmp_path: Path) -> None:
    control = fresh_controls(settings(tmp_path / "quota"))
    control.reserve_provider("actor")
    before = control.path.read_bytes()
    control.clock = lambda: 90000
    assert control.status()[0]["expired"]
    assert control.readiness()  # An expired lease no longer holds capacity (AUD-004).
    assert control.path.read_bytes() == before


def test_active_and_unknown_lease_are_refused(tmp_path: Path) -> None:
    control = fresh_controls(settings(tmp_path / "quota"))
    lease = control.reserve_provider("actor")
    before = counts(control)
    for candidate in (lease, "unknown"):
        with pytest.raises(ValueError):
            control.reconcile(candidate, provider_confirmed_terminal=True, evidence=proof())
    assert counts(control) == before


def test_concurrent_reconciliation_has_exactly_one_effect(tmp_path: Path) -> None:
    control = fresh_controls(settings(tmp_path / "quota"))
    lease = control.reserve_provider("actor")
    control.finish_provider(lease, terminal=False)
    before = counts(control)[0]
    with ThreadPoolExecutor(max_workers=4) as workers:
        results = list(
            workers.map(
                lambda _: control.reconcile(
                    lease, provider_confirmed_terminal=True, evidence=proof()
                ),
                range(8),
            )
        )
    assert sum(results) == 1
    assert counts(control) == (before, 0)
    reopened = TrafficControls(control.settings, clock=lambda: 100)
    assert not reopened.reconcile(lease, provider_confirmed_terminal=True, evidence=proof())


@pytest.mark.parametrize("outcome", ["expired", "unknown", "timeout", "", None, 123])
def test_nonterminal_outcomes_are_not_evidence(outcome: str) -> None:
    with pytest.raises(ValueError):
        TerminalEvidence("a" * 64, "request", outcome, "operator")


def test_original_operator_cli_requires_store_binding_and_preserves_status(tmp_path: Path) -> None:
    control = fresh_controls(settings(tmp_path / "quota"))
    lease = control.reserve_provider("actor")
    control.finish_provider(lease, terminal=False)
    env = dict(os.environ)
    env.update(
        {
            "APP_ENV": "test",
            "TRAFFIC_CONTROLS_ENABLED": "true",
            "TRAFFIC_STORE_PATH": str(control.path),
            "TRAFFIC_KEY_SECRET": control.secret,
            "DATABASE_URL": "postgresql+psycopg://offline:offline@127.0.0.1:9/offline",
            "LLM_API_KEY": "",
            "LLM_LIVE_TESTS": "false",
        }
    )
    cwd = Path(__file__).resolve().parents[1]
    command = [sys.executable, "-m", "app.usage_controls"]
    before = control.path.read_bytes()
    result = subprocess.run(command + ["status"], cwd=cwd, env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert json.loads(result.stdout)["leases"][0]["lease_id"] == lease
    assert control.path.read_bytes() == before
    evidence = tmp_path / "proof.json"
    evidence.write_text(
        json.dumps(
            {
                "lease_id": lease,
                "provider_confirmed_terminal": True,
                "provider_request_reference": "synthetic-confirmed-request",
                "outcome": "completed",
            }
        )
    )
    backup = tmp_path / "original-backup.sqlite3"
    arguments = [
        "reconcile",
        "--lease-id",
        lease,
        "--confirm-provider-terminal",
        "--evidence-file",
        str(evidence),
        "--expected-store",
        str(tmp_path / "wrong"),
        "--backup-file",
        str(backup),
        "--operator",
        "synthetic-operator",
    ]
    denied = subprocess.run(command + arguments, cwd=cwd, env=env, capture_output=True, text=True)
    assert denied.returncode == 1
    assert control.path.read_bytes() == before
    assert not backup.exists()
    arguments[arguments.index(str(tmp_path / "wrong"))] = str(control.path)
    admitted = subprocess.run(command + arguments, cwd=cwd, env=env, capture_output=True, text=True)
    assert admitted.returncode == 0
    assert json.loads(admitted.stdout)["leases"] == []
    with sqlite3.connect(backup) as db:
        assert db.execute("SELECT id FROM leases").fetchall() == [(lease,)]

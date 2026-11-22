"""Trusted local operator commands; never an HTTP reconciliation endpoint."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from app.core.config import get_settings
from app.core.operator_evidence import ReconciliationEvidence
from app.core.traffic import (
    TerminalEvidence,
    TrafficControls,
    TrafficUnavailable,
    get_traffic_controls,
)


def _reconcile(args: argparse.Namespace, controls: TrafficControls) -> None:
    """Bind operator file effects before any backup or terminal lease transition."""
    if args.expected_store.resolve() != controls.path:
        raise ValueError("The configured store does not match the approved target.")
    paths = ReconciliationEvidence(controls.path)
    raw = paths.terminal_record(args.evidence_file)
    backup_path = paths.new_backup(args.backup_file)
    proof = json.loads(raw)
    if not isinstance(proof, dict):
        raise ValueError("Provider evidence must be a structured terminal record.")
    if (
        proof.get("lease_id") != args.lease_id
        or proof.get("provider_confirmed_terminal") is not True
    ):
        raise ValueError("Provider evidence is not for the selected terminal lease.")
    evidence = TerminalEvidence(
        reference_sha256=hashlib.sha256(raw).hexdigest(),
        provider_request_reference=proof["provider_request_reference"],
        outcome=proof["outcome"],
        operator=args.operator,
    )
    _backup_store(controls.path, backup_path)
    controls.reconcile(args.lease_id, provider_confirmed_terminal=True, evidence=evidence)


def _backup_store(store: Path, destination: Path) -> None:
    """Reserve a private new file, copy read-only state and close both handles."""
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    with (
        closing(sqlite3.connect(store.as_uri() + "?mode=ro", uri=True)) as source,
        closing(sqlite3.connect(destination.as_uri() + "?mode=rw", uri=True)) as backup,
    ):
        source.backup(backup)
        if backup.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Pre-reconciliation backup validation failed.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("initialize", "status", "reconcile"))
    parser.add_argument("--lease-id")
    parser.add_argument("--confirm-provider-terminal", action="store_true")
    parser.add_argument("--evidence-file", type=Path)
    parser.add_argument("--expected-store", type=Path)
    parser.add_argument("--backup-file", type=Path)
    parser.add_argument("--operator")
    args = parser.parse_args()
    if args.action == "reconcile" and not (
        args.lease_id
        and args.confirm_provider_terminal
        and args.evidence_file
        and args.expected_store
        and args.backup_file
        and args.operator
    ):
        parser.error(
            "Reconciliation requires lease ID, confirmation, evidence file, expected store, "
            "new private backup file and operator identity."
        )
    try:
        controls = (
            TrafficControls(get_settings(), initialize=True)
            if args.action == "initialize"
            else get_traffic_controls()
        )
        if controls is None:
            print(json.dumps({"enabled": False}))
            return 1
        if args.action == "reconcile":
            _reconcile(args, controls)
        leases = controls.status()
        print(
            json.dumps(
                {
                    "enabled": True,
                    "leases": leases,
                }
            )
        )
        return 0
    except TrafficUnavailable:
        print(json.dumps({"error_code": "usage_controls_unavailable"}))
        return 1
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        print(json.dumps({"error_code": "reconciliation_refused"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

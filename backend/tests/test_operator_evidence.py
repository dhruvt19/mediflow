"""Operator file arguments cannot reach unrelated files or overwrite existing data."""

from pathlib import Path

import pytest

from app.core.operator_evidence import ReconciliationEvidence


def test_reconciliation_paths_reject_unrelated_input_and_output(tmp_path: Path) -> None:
    private = tmp_path / "private"
    private.mkdir()
    store = private / "traffic.sqlite3"
    store.write_bytes(b"existing quota store")
    unrelated = tmp_path / "unrelated.json"
    unrelated.write_text('{"private":"retained"}', encoding="utf-8")
    boundary = ReconciliationEvidence(store)
    with pytest.raises(ValueError):
        boundary.terminal_record(unrelated)
    with pytest.raises(ValueError):
        boundary.new_backup(tmp_path / "outside.sqlite3")
    with pytest.raises(ValueError):
        boundary.new_backup(store)
    assert store.read_bytes() == b"existing quota store"
    assert unrelated.read_text(encoding="utf-8") == '{"private":"retained"}'


def test_reconciliation_evidence_accepts_only_bounded_private_json(tmp_path: Path) -> None:
    store = tmp_path / "quota.sqlite3"
    store.touch()
    boundary = ReconciliationEvidence(store)
    evidence = tmp_path / "terminal.json"
    evidence.write_bytes(b"{}")
    assert boundary.terminal_record(evidence) == b"{}"
    evidence.write_bytes(b" " * 65_537)
    with pytest.raises(ValueError):
        boundary.terminal_record(evidence)
    assert boundary.new_backup(tmp_path / "new.sqlite3") == tmp_path / "new.sqlite3"

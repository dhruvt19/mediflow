"""AUD-050: append-only audit metadata holds references, never clinical content."""

from __future__ import annotations

import ast
import uuid
from pathlib import Path

import pytest

from app.services.audit_metadata_policy import (
    AUDIT_METADATA_KEYS,
    REDACTED,
    AuditMetadataPolicy,
    AuditMetadataViolation,
)

APP = Path(__file__).resolve().parents[1] / "app"


def test_references_counts_and_enums_pass_unchanged() -> None:
    metadata = {
        "patient_id": str(uuid.uuid4()),
        "status": "active",
        "line_count": 3,
        "truncated": False,
        "fields_updated": ["first_name", "phone_number"],
        "locked_until": "2026-11-27T15:00:00+00:00",
        "invoice_number": "INV-000003",
        "previous_revision_id": None,
    }
    assert AuditMetadataPolicy(strict=True).apply(metadata) == metadata


@pytest.mark.parametrize(
    "key,value",
    [
        ("status", "Metformin 500 mg twice daily"),
        ("field", "x" * 129),
        ("fields_updated", ["fine", "not fine at all"]),
        ("changed", [["nested"]]),
        ("status", {"nested": "dict"}),
        ("amount_minor", float("nan")),
    ],
)
def test_content_is_refused_in_strict_mode(key: str, value: object) -> None:
    with pytest.raises(AuditMetadataViolation):
        AuditMetadataPolicy(strict=True).apply({key: value})


def test_content_is_redacted_outside_strict_mode() -> None:
    result = AuditMetadataPolicy(strict=False).apply(
        {"status": "Patient reports chest pain", "patient_id": "p-1"}
    )
    assert result == {"status": REDACTED, "patient_id": "p-1"}


def test_unregistered_keys_are_refused_or_dropped() -> None:
    with pytest.raises(AuditMetadataViolation):
        AuditMetadataPolicy(strict=True).apply({"name": "Metformin"})
    assert AuditMetadataPolicy(strict=False).apply({"name": "Metformin", "status": "x"}) == {
        "status": "x"
    }


def test_medication_names_are_not_a_registered_key() -> None:
    assert "name" not in AUDIT_METADATA_KEYS


def _literal_audit_metadata_keys() -> dict[str, set[str]]:
    """Keys of every ``metadata={...}`` literal passed to ``*.record(...)`` in app code."""

    found: dict[str, set[str]] = {}
    for path in APP.rglob("*.py"):
        if "evaluation" in path.parts:
            continue  # evaluation datasets carry their own (non-audit) metadata
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr != "record":
                continue
            for keyword in node.keywords:
                if keyword.arg == "metadata" and isinstance(keyword.value, ast.Dict):
                    for key in keyword.value.keys:
                        if isinstance(key, ast.Constant) and isinstance(key.value, str):
                            found.setdefault(key.value, set()).add(
                                f"{path.relative_to(APP)}:{node.lineno}"
                            )
    return found


def test_every_audit_metadata_key_written_by_the_app_is_registered() -> None:
    unregistered = {
        key: sorted(places)
        for key, places in _literal_audit_metadata_keys().items()
        if key not in AUDIT_METADATA_KEYS
    }
    assert unregistered == {}, f"register these keys or stop writing them: {unregistered}"

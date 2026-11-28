"""Refused requests change nothing except one access-denial audit row (AUD-007)."""

from __future__ import annotations

import json
import uuid

from app.db.session import SessionLocal
from app.models.audit_event import AuditEvent
from phase12_e2e.storage import DatabaseSnapshot

AUDIT_TABLE = "public.audit_events"
DENIAL_METADATA_KEYS = frozenset(
    {
        "http_status",
        "method",
        "route",
        "error_code",
        "patient_id",
        "encounter_id",
        "reason",
        "correlation_id",
    }
)


def assert_only_denial_audited(before: DatabaseSnapshot, after: DatabaseSnapshot) -> None:
    """Every table is unchanged, except at most one new access-denial audit row.

    No existing audit row may change, and the new row's metadata holds only
    identifiers and route templates - never request content.
    """
    assert before.rows.keys() == after.rows.keys()
    for table, rows in before.rows.items():
        if table != AUDIT_TABLE:
            assert rows == after.rows[table], f"Refused request changed {table}"
    old = before.rows.get(AUDIT_TABLE, {})
    new = after.rows.get(AUDIT_TABLE, {})
    assert all(new.get(key) == digest for key, digest in old.items()), "Audit row changed"
    added = [key for key in new if key not in old]
    assert len(added) <= 1, f"Refused request wrote {len(added)} audit rows"
    if not added:
        return
    with SessionLocal() as session:  # Snapshot keys are JSON arrays of the primary key.
        row = session.get(AuditEvent, uuid.UUID(json.loads(added[0])[0]))
    assert row is not None
    assert row.action == "access.permission_denied" or row.action.endswith(".access_denied")
    assert getattr(row.outcome, "value", row.outcome) == "failure"
    assert not (set(row.event_metadata or {}) - DENIAL_METADATA_KEYS)

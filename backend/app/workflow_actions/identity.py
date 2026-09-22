"""Deterministic identity of one logical workflow action.

The same logical action is:

* the same ``workflow_id`` (enforced by the unique constraint, not by this
  hash), and
* the same action type, and
* the same canonical parameters.

Canonical parameters include the clinical text the doctor submitted
(appointment reason, task title and description, draft subject and body)
and timezone-normalized instants. They do not include the request time, a
random id, or the caller's identity. Two payloads that differ only by
timezone offset of the same instant hash to the same key.

The hash is what is stored. The source text is not copied into
``input_metadata``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import Enum


def logical_action_idempotency_key(*, action_type: str, parameters: Mapping[str, object]) -> str:
    payload = {
        "action_type": action_type,
        "parameters": _json_ready(dict(parameters)),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def advisory_lock_keys(workflow_id: str, action_type: str, idempotency_key: str) -> tuple[int, int]:
    """Two signed 32-bit keys for ``pg_advisory_xact_lock(int, int)``.

    The lock covers one logical action only. A hash collision with an
    unrelated action only causes extra waiting. The unique constraint
    remains the authority that prevents a second side effect.
    """

    digest = hashlib.sha256(f"{workflow_id}:{action_type}:{idempotency_key}".encode()).digest()
    key1 = int.from_bytes(digest[:4], "big", signed=True)
    key2 = int.from_bytes(digest[4:8], "big", signed=True)
    return key1, key2


def _json_ready(value: object) -> object:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("timezone-aware datetime is required")
        return value.astimezone(UTC).isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if value is None or isinstance(value, str | int | bool):
        return value
    raise TypeError(f"Unsupported idempotency parameter type: {type(value).__name__}")

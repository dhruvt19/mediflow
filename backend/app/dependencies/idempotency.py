"""Dependency for reading the optional ``Idempotency-Key`` request header.

The key is stored in a ``String(255)`` column and echoed into replay lookups, so
it is validated before it reaches the database (AUD-016): a 400-character key used
to surface as an HTTP 500. Clients send UUIDs; any short opaque token is accepted.
"""

from __future__ import annotations

import re

from fastapi import Header

from app.core.exceptions import InvalidIdempotencyKeyError

IDEMPOTENCY_KEY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")


def get_idempotency_key(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str | None:
    if idempotency_key is None or idempotency_key == "":
        return None
    if not IDEMPOTENCY_KEY_PATTERN.fullmatch(idempotency_key):
        raise InvalidIdempotencyKeyError()
    return idempotency_key

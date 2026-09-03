"""Dependency for reading the optional ``Idempotency-Key`` request header."""

from __future__ import annotations

from fastapi import Header


def get_idempotency_key(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str | None:
    return idempotency_key

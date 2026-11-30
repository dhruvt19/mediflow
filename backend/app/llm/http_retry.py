"""Provider-response helpers shared by the LLM HTTP clients.

Kept apart from ``app.llm.client`` so each provider adapter can use them
without importing the client factory, which imports the adapters.
"""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import ceil


def retry_after_seconds(value: str | None) -> int | None:
    """Parse bounded HTTP delay/date metadata without exposing provider bodies."""
    if value is None or len(value) > 128:
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        return int(value)
    try:
        instant = parsedate_to_datetime(value)
        if instant.tzinfo is None:
            return None
        return max(0, ceil((instant - datetime.now(UTC)).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return None


def optional_int(value: object) -> int | None:
    """An integer token count from a provider body, never a bool."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None

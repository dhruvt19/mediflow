"""Privacy-safe classification of vendor health failures."""

from __future__ import annotations


def failure_detail(error: Exception) -> str:
    """Expose only authorization versus availability, never vendor response bodies."""
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "meta", None), "status", None)
    return "unauthorized" if status in (401, 403) else "unreachable"

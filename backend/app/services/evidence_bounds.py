"""Fit an evidence payload to the model context without silently cutting it (AUD-042).

A plain ``text[:limit]`` cut evidence mid-line, could drop the closing tag, and
gave the model no sign that the record was incomplete. Here whole lines are kept,
and an explicit note says the evidence was shortened.
"""

from __future__ import annotations

TRUNCATION_NOTE = (
    "NOTE: this evidence was shortened to fit the model context - it is NOT the "
    "complete record. Do not treat missing items as absent."
)


def join_within(lines: list[str], limit: int, *, closing: str | None = None) -> str:
    """Join ``lines``; when too long, keep whole lines, add the note and ``closing``."""

    text = "\n".join(lines)
    if len(text) <= limit:
        return text
    body = lines[:-1] if closing is not None and lines and lines[-1] == closing else lines
    tail = ["", TRUNCATION_NOTE, *([closing] if closing is not None else [])]
    budget = limit - len("\n".join(tail)) - 1
    kept: list[str] = []
    used = 0
    for line in body:
        cost = len(line) + (1 if kept else 0)
        if used + cost > budget:
            break
        kept.append(line)
        used += cost
    # The final slice only matters for limits smaller than the note itself.
    return "\n".join([*kept, *tail])[:limit]

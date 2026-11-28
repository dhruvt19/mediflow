"""Metadata keys an access audit event may carry (shared by the access log and the
audit metadata policy, kept apart so neither imports the other)."""

from __future__ import annotations

ACCESS_METADATA_KEYS = frozenset(
    {
        "patient_id",
        "encounter_id",
        "result_count",
        "reason",
        "http_status",
        "method",
        "route",
        "error_code",
        "format",
        "row_count",
        "truncated",
        "filters",
    }
)

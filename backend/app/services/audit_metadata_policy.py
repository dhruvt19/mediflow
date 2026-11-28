"""What may be written into append-only audit metadata (AUD-050).

``audit_events`` can never be updated or deleted - that is the point of an
audit trail - so anything copied into it stays forever. Patient data written
there could therefore never be erased or corrected. The policy is:

* **keys** must be registered below: references (ids), enums, counts, flags and
  timestamps that describe *what happened*, never clinical content;
* **values** must look like such references: no whitespace, at most 128
  characters, or numbers/booleans/``None``, or short lists of those.

The record itself (``entity_type`` + ``entity_id``) is how an auditor reaches
the content; the audit row only points at it.

A violation is a programming error. Under ``APP_ENV=test`` it raises, so CI
catches it; elsewhere the offending value is replaced by ``"[redacted]"`` and
logged by key name only, so a clinical action never fails because of its audit
row and the free text never reaches the table.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass

from app.core.audit_vocabulary import ACCESS_METADATA_KEYS
from app.core.logging import get_logger

logger = get_logger(__name__)

REDACTED = "[redacted]"

#: Every key application code writes into ``audit_events.event_metadata``.
AUDIT_METADATA_KEYS: frozenset[str] = frozenset(
    {
        # references
        "action_execution_id",
        "assigned_doctor_id",
        "doctor_id",
        "encounter_id",
        "intake_record_id",
        "intake_session_id",
        "invoice_id",
        "invoice_number",
        "patient_id",
        "previous_revision_id",
        "proposal_id",
        "proposal_ids",
        "request_id",
        "resource_id",
        "resulting_revision_id",
        "revision_id",
        "summary_id",
        "workflow_id",
        "correlation_id",
        "question_id",
        "sha256",
        # enums and states
        "action_type",
        "auth_method",
        "capability_profile",
        "resource_type",
        "category",
        "communication_type",
        "decision",
        "declined",
        "document_type",
        "error_code",
        "flow",
        "format",
        "from",
        "generation_status",
        "origin",
        "outcome",
        "provenance",
        "role",
        "source",
        "status",
        "to",
        "tool_name",
        "understanding",
        "validation_status",
        # field *names* (never values)
        "changed",
        "field",
        "fields_updated",
        "filters",
        # counts, amounts, versions, flags, times
        "amount_minor",
        "assertion_lexicon_version",
        "candidate_count",
        "claim_count",
        "conflict_count",
        "dropped_claim_count",
        "dropped_count",
        "encounter_count",
        "evidence_count",
        "feedback_present",
        "gap_count",
        "generation_attempt",
        "line_count",
        "locked_until",
        "max_regeneration_attempts",
        "proposal_count",
        "proposal_version",
        "reason_present",
        "review_decision_id",
        "clinical_document_id",
        "duration_ms",
        "row_count",
        "size_bytes",
        "symptom_count",
        "threshold",
        "token_version",
        "total_minor",
        "truncated",
    }
    | ACCESS_METADATA_KEYS
)

_REFERENCE_TEXT = re.compile(r"^[A-Za-z0-9_.:+\-/{}@]{0,128}$")
_MAX_LIST_ITEMS = 100


class AuditMetadataViolation(ValueError):
    """Audit metadata that would put content, not references, into the trail."""


@dataclass(frozen=True, slots=True)
class AuditMetadataPolicy:
    """Validates (strict) or redacts (lenient) one event's metadata."""

    strict: bool = False

    def apply(self, metadata: Mapping[str, object]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in metadata.items():
            if key not in AUDIT_METADATA_KEYS:
                self._violation(key, "is not a registered audit metadata key")
                continue
            if self._is_reference(value):
                result[key] = list(value) if isinstance(value, tuple) else value
            else:
                self._violation(key, "holds content rather than a reference")
                result[key] = REDACTED
        return result

    def _violation(self, key: str, problem: str) -> None:
        message = f"audit metadata {key!r} {problem}"
        if self.strict:
            raise AuditMetadataViolation(message)
        logger.error("audit metadata refused", extra={"metadata_key": key, "problem": problem})

    @classmethod
    def _is_reference(cls, value: object) -> bool:
        if value is None or isinstance(value, bool | int):
            return True
        if isinstance(value, float):
            return math.isfinite(value)
        if isinstance(value, str):
            return bool(_REFERENCE_TEXT.match(value))
        if isinstance(value, list | tuple):
            return len(value) <= _MAX_LIST_ITEMS and all(
                not isinstance(item, list | tuple | dict) and cls._is_reference(item)
                for item in value
            )
        return False

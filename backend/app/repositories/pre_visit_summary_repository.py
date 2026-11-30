"""Data-access operations for the ``PreVisitSummary`` entity.

Deliberately has **no update and no delete**: generated summaries are
append-only (enforced by a database trigger as well). Regenerating creates a
new row.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.llm.types import GenerationProvenance
from app.models.pre_visit_summary import PreVisitSummary


class PreVisitSummaryRepository:
    """Repository for ``PreVisitSummary`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, summary_id: uuid.UUID) -> PreVisitSummary | None:
        return self._session.get(PreVisitSummary, summary_id)

    def create(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID | None,
        version: int,
        generation_status: str,
        payload: dict[str, Any],
        provenance: GenerationProvenance | None,
        assertion_lexicon_version: str | None,
        correlation_id: str | None,
        created_by_id: uuid.UUID,
    ) -> PreVisitSummary:
        record = PreVisitSummary(
            patient_id=patient_id,
            encounter_id=encounter_id,
            version=version,
            generation_status=generation_status,
            payload=payload,
            prompt_version=provenance.prompt_version if provenance else None,
            assertion_lexicon_version=assertion_lexicon_version,
            correlation_id=correlation_id,
            created_by_id=created_by_id,
            llm_provider=provenance.provider if provenance else None,
            llm_model=provenance.model if provenance else None,
            prompt_sha256=provenance.prompt_sha256 if provenance else None,
        )
        self._session.add(record)
        self._session.flush()
        self._session.refresh(record)
        return record

    def list_for_patient(
        self, *, patient_id: uuid.UUID, limit: int, offset: int
    ) -> tuple[list[PreVisitSummary], int]:
        """One page of summaries for one patient.

        Filtered in SQL, never retrieved-then-filtered: an unauthorized record
        must not be read into the process at all.
        """

        where = PreVisitSummary.patient_id == patient_id
        total = self._session.execute(
            select(func.count()).select_from(PreVisitSummary).where(where)
        ).scalar_one()
        items = list(
            self._session.execute(
                select(PreVisitSummary)
                .where(where)
                .order_by(PreVisitSummary.version.desc(), PreVisitSummary.id.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return items, total

    def next_version(self, *, patient_id: uuid.UUID) -> int:
        """The next generation-order number for this patient.

        Takes a transaction-scoped advisory lock per patient first (AUD-050 /
        BE-16), so two summaries generated at the same moment cannot both read
        the same MAX and claim the same number; the unique constraint on
        ``(patient_id, version)`` is the backstop. The lock is held only from
        here to commit - after the model call, never around it.
        """

        self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"pre_visit_summary:{patient_id}"},
        )
        highest = self._session.execute(
            select(func.max(PreVisitSummary.version)).where(
                PreVisitSummary.patient_id == patient_id
            )
        ).scalar_one()
        return int(highest or 0) + 1

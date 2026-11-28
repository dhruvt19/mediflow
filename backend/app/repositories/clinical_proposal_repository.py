"""Data-access operations for the ``ClinicalProposal`` entity.

Persistence only. No authorization, no generation, no decision rules: the
service layer owns those. This repository deliberately exposes a
version-guarded status update so 11C-4 can implement optimistic concurrency
without inventing a second mechanism - it mirrors
``ClinicalDocumentRepository.apply_transition`` and
``PatientIntakeSessionRepository.update``.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.results import affected_rows
from app.models.clinical_proposal import ClinicalProposal


class ClinicalProposalRepository:
    """Repository for ``ClinicalProposal`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, proposal_id: uuid.UUID) -> ClinicalProposal | None:
        return self._session.get(ClinicalProposal, proposal_id)

    def create(
        self,
        *,
        proposal_id: uuid.UUID | None = None,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID | None,
        kind: str,
        action: str,
        rationale: str,
        grounding_verdict: str,
        grounding_reason: str,
        evidence: list[Any],
        evidence_refs: list[Any],
        conflicts: list[Any],
        information_gaps: list[Any],
        proposer: dict[str, Any],
        correlation_id: str | None,
        created_by_id: uuid.UUID,
    ) -> ClinicalProposal:
        record = ClinicalProposal(
            id=proposal_id or uuid.uuid4(),
            patient_id=patient_id,
            encounter_id=encounter_id,
            kind=kind,
            action=action,
            rationale=rationale,
            grounding_verdict=grounding_verdict,
            grounding_reason=grounding_reason,
            evidence=evidence,
            evidence_refs=evidence_refs,
            conflicts=conflicts,
            information_gaps=information_gaps,
            proposer=proposer,
            status="proposed",
            version=1,
            correlation_id=correlation_id,
            created_by_id=created_by_id,
        )
        self._session.add(record)
        self._session.flush()
        self._session.refresh(record)
        return record

    def list_for_patient(
        self, *, patient_id: uuid.UUID, limit: int, offset: int
    ) -> tuple[list[ClinicalProposal], int]:
        """One page of proposals for one patient, filtered in SQL.

        Never retrieve-then-filter: an unauthorized record must not be read
        into the process at all. Callers still authorize first.
        """

        where = ClinicalProposal.patient_id == patient_id
        total = self._session.execute(
            select(func.count()).select_from(ClinicalProposal).where(where)
        ).scalar_one()
        items = list(
            self._session.execute(
                select(ClinicalProposal)
                .where(where)
                .order_by(ClinicalProposal.created_at.desc(), ClinicalProposal.id.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return items, total

    def list_filtered(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID | None = None,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[ClinicalProposal], int]:
        """One page of proposals matching the supplied filters.

        Every filter is applied in SQL - never retrieve-then-filter - so a
        proposal outside the caller's authorization or the requested scope is
        never read into the process. ``patient_id`` is required because
        proposal listing is always patient-scoped.
        """

        where = [ClinicalProposal.patient_id == patient_id]
        if encounter_id is not None:
            where.append(ClinicalProposal.encounter_id == encounter_id)
        if status is not None:
            where.append(ClinicalProposal.status == status)

        total = self._session.execute(
            select(func.count()).select_from(ClinicalProposal).where(*where)
        ).scalar_one()
        items = list(
            self._session.execute(
                select(ClinicalProposal)
                .where(*where)
                .order_by(ClinicalProposal.created_at.desc(), ClinicalProposal.id.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return items, total

    def apply_status(
        self,
        proposal: ClinicalProposal,
        *,
        expected_version: int,
        status: str,
    ) -> bool:
        """Move the proposal to ``status`` iff it still carries ``expected_version``.

        Returns ``True`` on success, ``False`` when a concurrent decision
        already advanced the version - the caller must translate that into a
        typed 409, exactly as ``ClinicalDocumentRepository.apply_transition``
        does. The version is incremented atomically in the same statement.
        """

        statement = (
            update(ClinicalProposal)
            .where(
                ClinicalProposal.id == proposal.id,
                ClinicalProposal.version == expected_version,
            )
            .values(status=status, version=ClinicalProposal.version + 1)
        )
        result = self._session.execute(statement)
        self._session.flush()
        return affected_rows(result) == 1

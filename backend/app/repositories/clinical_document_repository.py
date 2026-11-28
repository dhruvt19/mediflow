"""Data-access operations for the ``ClinicalDocument`` entity.

``apply_transition``/``update_content`` use an optimistic-concurrency
``UPDATE ... WHERE id = :id AND version = :expected_version`` — the number
of matched rows tells the caller (``ClinicalDocumentService``) whether the
write actually landed or lost a race to a concurrent transition.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import NamedTuple

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.results import affected_rows
from app.models.clinical_document import ClinicalDocument
from app.models.encounter import Encounter
from app.models.enums import ClinicalDocumentStatus, ClinicalDocumentType


class ClinicalDocumentMetadataRow(NamedTuple):
    """Column-restricted finalized-document projection (no ``content``)."""

    id: uuid.UUID
    encounter_id: uuid.UUID
    document_type: ClinicalDocumentType
    status: ClinicalDocumentStatus
    created_at: datetime


class ClinicalDocumentRepository:
    """Repository for ``ClinicalDocument`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, document_id: uuid.UUID) -> ClinicalDocument | None:
        return self._session.get(ClinicalDocument, document_id)

    def get_for_encounter(
        self, document_id: uuid.UUID, encounter_id: uuid.UUID
    ) -> ClinicalDocument | None:
        """Load a document only when it belongs to ``encounter_id``.

        A missing id and an id stored on another encounter both match no row.
        The caller cannot tell those cases apart from this result.
        """

        statement = select(ClinicalDocument).where(
            ClinicalDocument.id == document_id,
            ClinicalDocument.encounter_id == encounter_id,
        )
        return self._session.execute(statement).scalar_one_or_none()

    def create(
        self,
        *,
        encounter_id: uuid.UUID,
        document_type: ClinicalDocumentType,
        content: str,
        authored_by_id: uuid.UUID,
    ) -> ClinicalDocument:
        document = ClinicalDocument(
            encounter_id=encounter_id,
            document_type=document_type,
            content=content,
            authored_by_id=authored_by_id,
            status=ClinicalDocumentStatus.DRAFTED,
            version=1,
        )
        self._session.add(document)
        self._session.flush()
        self._session.refresh(document)
        return document

    def update_content(
        self, document: ClinicalDocument, *, content: str, expected_version: int
    ) -> bool:
        """Update content while in ``drafted`` status. Returns ``True`` if
        the optimistic-concurrency check matched and the row was updated."""

        statement = (
            update(ClinicalDocument)
            .where(
                ClinicalDocument.id == document.id,
                ClinicalDocument.version == expected_version,
            )
            .values(content=content, version=ClinicalDocument.version + 1)
        )
        result = self._session.execute(statement)
        self._session.flush()
        return affected_rows(result) == 1

    def apply_transition(
        self,
        document: ClinicalDocument,
        *,
        new_status: ClinicalDocumentStatus,
        expected_version: int,
        reviewed_by_id: uuid.UUID | None = None,
        rejection_reason: str | None = None,
    ) -> bool:
        """Atomically move ``document`` to ``new_status`` iff its version
        still matches ``expected_version``. Returns ``True`` on success,
        ``False`` if a concurrent transition already changed the version
        (the caller must translate this into a 409 Conflict)."""

        values: dict[str, object] = {
            "status": new_status,
            "version": ClinicalDocument.version + 1,
            "rejection_reason": rejection_reason,
        }
        if reviewed_by_id is not None:
            values["reviewed_by_id"] = reviewed_by_id

        statement = (
            update(ClinicalDocument)
            .where(
                ClinicalDocument.id == document.id,
                ClinicalDocument.version == expected_version,
            )
            .values(**values)
        )
        result = self._session.execute(statement)
        self._session.flush()
        return affected_rows(result) == 1

    def list_finalized_metadata_for_encounter(
        self, encounter_id: uuid.UUID, *, limit: int
    ) -> list[ClinicalDocumentMetadataRow]:
        """Encounter-scoped, finalized-only, metadata-only document list.

        ``content`` / ``rejection_reason`` / author fields are never
        selected. Ordering is deterministic: ``created_at DESC, id DESC``.
        """

        statement = (
            select(
                ClinicalDocument.id,
                ClinicalDocument.encounter_id,
                ClinicalDocument.document_type,
                ClinicalDocument.status,
                ClinicalDocument.created_at,
            )
            .where(
                ClinicalDocument.encounter_id == encounter_id,
                ClinicalDocument.status == ClinicalDocumentStatus.FINALIZED,
            )
            .order_by(ClinicalDocument.created_at.desc(), ClinicalDocument.id.desc())
            .limit(limit)
        )
        return [
            ClinicalDocumentMetadataRow(
                id=row.id,
                encounter_id=row.encounter_id,
                document_type=row.document_type,
                status=row.status,
                created_at=row.created_at,
            )
            for row in self._session.execute(statement).all()
        ]

    def list_for_encounter(
        self, encounter_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[ClinicalDocument], int]:
        statement = select(ClinicalDocument).where(ClinicalDocument.encounter_id == encounter_id)
        count_statement = (
            select(func.count())
            .select_from(ClinicalDocument)
            .where(ClinicalDocument.encounter_id == encounter_id)
        )
        total = self._session.execute(count_statement).scalar_one()
        statement = (
            statement.order_by(ClinicalDocument.created_at.desc()).limit(limit).offset(offset)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total

    def recent_for_encounters(
        self, encounter_ids: Sequence[uuid.UUID], *, per_encounter: int
    ) -> dict[uuid.UUID, tuple[list[ClinicalDocument], int]]:
        """Up to ``per_encounter`` newest documents per encounter, plus each
        encounter's total, in one query (AUD-044).

        Window functions rank and count within each encounter, so the result
        matches calling ``list_for_encounter(limit=per_encounter)`` for every
        encounter - without one round trip (two queries) per encounter.
        """

        if not encounter_ids:
            return {}
        rank = (
            func.row_number()
            .over(
                partition_by=ClinicalDocument.encounter_id,
                order_by=(ClinicalDocument.created_at.desc(), ClinicalDocument.id.desc()),
            )
            .label("rank")
        )
        total = func.count().over(partition_by=ClinicalDocument.encounter_id).label("total")
        ranked = (
            select(ClinicalDocument.id.label("document_id"), rank, total)
            .where(ClinicalDocument.encounter_id.in_(encounter_ids))
            .subquery()
        )
        statement = (
            select(ClinicalDocument, ranked.c.total)
            .join(ranked, ranked.c.document_id == ClinicalDocument.id)
            .where(ranked.c.rank <= per_encounter)
            .order_by(ClinicalDocument.encounter_id, ranked.c.rank)
        )
        result: dict[uuid.UUID, tuple[list[ClinicalDocument], int]] = {}
        for document, count in self._session.execute(statement):
            documents, _ = result.get(document.encounter_id, ([], 0))
            documents.append(document)
            result[document.encounter_id] = (documents, int(count))
        return result

    def list_scoped_by_status(
        self,
        *,
        status: ClinicalDocumentStatus | None,
        doctor_id: uuid.UUID | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ClinicalDocument], int]:
        """Cross-encounter list for review queues (e.g. pending review).

        ``doctor_id`` scopes the result to documents on encounters assigned
        to that doctor (``None`` = unscoped, i.e. admin). Ordering is FIFO —
        ``updated_at ASC, id ASC`` — because a review queue serves the
        longest-waiting item first, unlike the recency-ordered per-encounter
        list above.
        """

        statement = select(ClinicalDocument)
        count_statement = select(func.count()).select_from(ClinicalDocument)
        if status is not None:
            statement = statement.where(ClinicalDocument.status == status)
            count_statement = count_statement.where(ClinicalDocument.status == status)
        if doctor_id is not None:
            statement = statement.join(
                Encounter, ClinicalDocument.encounter_id == Encounter.id
            ).where(Encounter.assigned_doctor_id == doctor_id)
            count_statement = count_statement.join(
                Encounter, ClinicalDocument.encounter_id == Encounter.id
            ).where(Encounter.assigned_doctor_id == doctor_id)
        total = self._session.execute(count_statement).scalar_one()
        statement = (
            statement.order_by(ClinicalDocument.updated_at.asc(), ClinicalDocument.id.asc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total

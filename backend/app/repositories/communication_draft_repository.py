"""Persistence for unsent patient communication drafts."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.communication_draft import CommunicationDraft
from app.models.encounter import Encounter
from app.models.enums import CommunicationDraftStatus, CommunicationDraftType


class CommunicationDraftRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, draft_id: uuid.UUID) -> CommunicationDraft | None:
        return self._session.get(CommunicationDraft, draft_id)

    def get_by_action_execution_id(
        self, action_execution_id: uuid.UUID
    ) -> CommunicationDraft | None:
        statement = select(CommunicationDraft).where(
            CommunicationDraft.action_execution_id == action_execution_id
        )
        return self._session.execute(statement).scalars().first()

    def create(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID,
        workflow_id: uuid.UUID,
        action_execution_id: uuid.UUID,
        communication_type: CommunicationDraftType,
        subject: str,
        body: str,
        created_by_id: uuid.UUID,
    ) -> CommunicationDraft:
        draft = CommunicationDraft(
            patient_id=patient_id,
            encounter_id=encounter_id,
            workflow_id=workflow_id,
            action_execution_id=action_execution_id,
            communication_type=communication_type,
            subject=subject,
            body=body,
            status=CommunicationDraftStatus.DRAFT,
            created_by_id=created_by_id,
        )
        self._session.add(draft)
        self._session.flush()
        return draft

    def list_visible(
        self,
        *,
        limit: int,
        offset: int,
        assigned_doctor_id: uuid.UUID | None,
    ) -> tuple[list[CommunicationDraft], int]:
        statement = select(CommunicationDraft).join(
            Encounter, Encounter.id == CommunicationDraft.encounter_id
        )
        count_statement = (
            select(func.count())
            .select_from(CommunicationDraft)
            .join(Encounter, Encounter.id == CommunicationDraft.encounter_id)
        )
        if assigned_doctor_id is not None:
            statement = statement.where(Encounter.assigned_doctor_id == assigned_doctor_id)
            count_statement = count_statement.where(
                Encounter.assigned_doctor_id == assigned_doctor_id
            )
        total = self._session.execute(count_statement).scalar_one()
        statement = statement.order_by(
            CommunicationDraft.created_at.desc(), CommunicationDraft.id.desc()
        )
        statement = statement.limit(limit).offset(offset)
        return list(self._session.execute(statement).scalars().all()), total

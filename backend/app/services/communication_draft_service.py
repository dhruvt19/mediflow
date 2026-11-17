"""Create and read unsent communication drafts."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import (
    CommunicationDraftNotFoundError,
    EncounterNotFoundError,
    WorkflowActionValidationError,
)
from app.models.communication_draft import CommunicationDraft
from app.models.enums import AuditAction, CommunicationDraftType, UserRole
from app.models.user import User
from app.repositories.communication_draft_repository import CommunicationDraftRepository
from app.repositories.encounter_repository import EncounterRepository
from app.services.audit_service import AuditService
from app.services.encounter_service import EncounterService


class CommunicationDraftService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._drafts = CommunicationDraftRepository(session)
        self._encounters = EncounterRepository(session)
        self._encounter_service = EncounterService(session)
        self._audit = AuditService(session)

    def create_from_action(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID,
        workflow_id: uuid.UUID,
        action_execution_id: uuid.UUID,
        communication_type: CommunicationDraftType,
        subject: str,
        body: str,
        actor: User,
        correlation_id: str | None = None,
    ) -> CommunicationDraft:
        encounter = self._encounters.get_by_id(encounter_id)
        if encounter is None or encounter.patient_id != patient_id:
            raise WorkflowActionValidationError("The patient does not match the encounter.")
        if encounter.assigned_doctor_id != actor.id:
            raise WorkflowActionValidationError("The actor is not the encounter's assigned doctor.")

        draft = self._drafts.create(
            patient_id=patient_id,
            encounter_id=encounter_id,
            workflow_id=workflow_id,
            action_execution_id=action_execution_id,
            communication_type=communication_type,
            subject=subject,
            body=body,
            created_by_id=actor.id,
        )
        self._audit.record(
            actor_id=actor.id,
            action=AuditAction.COMMUNICATION_DRAFT_CREATED.value,
            correlation_id=correlation_id,
            entity_type="communication_draft",
            entity_id=draft.id,
            metadata={
                "workflow_id": str(workflow_id),
                "encounter_id": str(encounter_id),
                "action_execution_id": str(action_execution_id),
                "communication_type": communication_type.value,
            },
        )
        return draft

    def get_draft(self, draft_id: uuid.UUID, *, current_user: User) -> CommunicationDraft:
        draft = self._drafts.get_by_id(draft_id)
        if draft is None:
            raise CommunicationDraftNotFoundError()
        try:
            self._encounter_service.get_scoped_encounter(
                draft.encounter_id, current_user=current_user
            )
        except EncounterNotFoundError:
            raise CommunicationDraftNotFoundError() from None
        return draft

    def list_drafts(
        self, *, limit: int, offset: int, current_user: User
    ) -> tuple[list[CommunicationDraft], int]:
        doctor_id = current_user.id if current_user.role is UserRole.DOCTOR else None
        return self._drafts.list_visible(limit=limit, offset=offset, assigned_doctor_id=doctor_id)

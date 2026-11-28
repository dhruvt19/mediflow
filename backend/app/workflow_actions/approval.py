"""Authorization gate for executing or inspecting workflow actions.

Reads the LangGraph checkpoint only to learn whether the assigned doctor
already approved and a clinical document was persisted. It does not select
an action and it does not trust identifiers from the request body.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import (
    WorkflowActionApprovalRequiredError,
    WorkflowActionNotAllowedError,
    WorkflowActionValidationError,
    WorkflowExecutionError,
    WorkflowNotFoundError,
)
from app.core.logging import get_logger
from app.models.encounter import Encounter
from app.models.enums import UserRole
from app.models.user import User
from app.orchestration.runtime import GraphRuntime
from app.orchestration.state import ReviewDecision
from app.repositories.clinical_document_repository import ClinicalDocumentRepository
from app.services.encounter_service import EncounterService

logger = get_logger(__name__)


@dataclass(frozen=True)
class ApprovedActionSubject:
    workflow_id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    assigned_doctor_id: uuid.UUID
    clinical_document_id: uuid.UUID
    correlation_id: str | None = None


class WorkflowActionGate:
    def __init__(self, session: Session, runtime: GraphRuntime) -> None:
        self._session = session
        self._runtime = runtime
        self._encounters = EncounterService(session)
        self._documents = ClinicalDocumentRepository(session)

    def authorize_execution(
        self, workflow_id: uuid.UUID, *, current_user: User
    ) -> ApprovedActionSubject:
        values = self._values(workflow_id)
        encounter = self._scoped_encounter(values, workflow_id, current_user=current_user)
        if (
            current_user.role is not UserRole.DOCTOR
            or current_user.id != encounter.assigned_doctor_id
        ):
            raise WorkflowActionNotAllowedError()
        if values.get("human_review_decision") != ReviewDecision.APPROVE.value:
            raise WorkflowActionApprovalRequiredError()
        document_id = _uuid_or_none(values.get("clinical_document_id"))
        if document_id is None:
            raise WorkflowActionApprovalRequiredError()
        document = self._documents.get_by_id(document_id)
        if document is None or document.encounter_id != encounter.id:
            raise WorkflowActionApprovalRequiredError()

        state_patient_id = _uuid_or_none(values.get("patient_id"))
        if state_patient_id != encounter.patient_id:
            raise WorkflowActionValidationError(
                "The workflow patient does not match the encounter."
            )
        return ApprovedActionSubject(
            workflow_id=workflow_id,
            encounter_id=encounter.id,
            patient_id=encounter.patient_id,
            assigned_doctor_id=encounter.assigned_doctor_id,
            clinical_document_id=document.id,
            correlation_id=values.get("correlation_id"),
        )

    def authorize_read(self, workflow_id: uuid.UUID, *, current_user: User) -> uuid.UUID:
        """Encounter id when the caller may inspect the workflow.

        Admin may inspect. An unassigned doctor receives the same
        not-found error as workflow GET. Approval is not required to list
        executions.
        """

        values = self._values(workflow_id)
        encounter = self._scoped_encounter(values, workflow_id, current_user=current_user)
        return encounter.id

    def _scoped_encounter(
        self, values: dict[str, Any], workflow_id: uuid.UUID, *, current_user: User
    ) -> Encounter:
        if not values:
            raise WorkflowNotFoundError()
        encounter_id = _uuid_or_none(values.get("encounter_id"))
        state_workflow_id = _uuid_or_none(values.get("workflow_id"))
        if encounter_id is None or state_workflow_id != workflow_id:
            raise WorkflowNotFoundError()
        return self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)

    def _values(self, workflow_id: uuid.UUID) -> dict[str, Any]:
        try:
            snapshot = self._runtime.get_state(workflow_id=workflow_id)
        except Exception as exc:  # noqa: BLE001 - checkpoint failures stay server-side
            raise WorkflowExecutionError() from exc
        values = snapshot.values or {}
        return dict(values)


def _uuid_or_none(value: object) -> uuid.UUID | None:
    if value is None or value == "":
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None

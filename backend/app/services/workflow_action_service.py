"""Execute one approved workflow action, exactly once per logical request.

Transaction boundary
--------------------
This service does not commit. The caller (``IdempotencyService`` for HTTP,
or the test) commits. The execution row, the side effect, and the audit
events are one database transaction.

That transaction is not the LangGraph checkpoint transaction. Under the
Phase 8 trigger decision, approving a workflow still runs the existing
mock action node and can reach ``completed`` without executing a real
action. A real action is a later, explicit request. A failed action does
not roll back the clinical document persisted at approval.

Idempotency
-----------
The same logical action is the same workflow, action type, and canonical
parameters (see ``logical_action_idempotency_key``). The unique constraint
``uq_workflow_action_executions_logical_action`` is the authority.
``pg_advisory_xact_lock`` on that same identity serializes concurrent
callers so the loser observes the winner's committed row instead of
racing the INSERT.

A successful execution is never repeated. A failed execution that has no
linked side effect may be retried (``failed -> running``); the side effect
still cannot be duplicated because the retry reuses the same row and
checks for a linked resource first.

Crash recovery
--------------
A crash before commit rolls the attempt back, including a ``running``
row that was only flushed. A committed row is ``succeeded`` or ``failed``.
If a ``running`` row is nevertheless visible, the previous transaction has
ended (the advisory lock is free). This service reuses that row: a linked
side effect is recorded as success, and the absence of one means the side
effect did not commit and may be performed once.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AppointmentOverlapError,
    InvalidSchedulingDataError,
    TransactionRetryableError,
    WorkflowActionExecutionError,
)
from app.core.logging import get_logger
from app.core.observability import observed
from app.models.enums import (
    AuditAction,
    AuditOutcome,
    CommunicationDraftType,
    WorkflowActionStatus,
    WorkflowActionType,
)
from app.models.user import User
from app.models.workflow_action_execution import WorkflowActionExecution
from app.orchestration.runtime import GraphRuntime
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.communication_draft_repository import CommunicationDraftRepository
from app.repositories.patient_task_repository import PatientTaskRepository
from app.repositories.workflow_action_execution_repository import (
    WorkflowActionExecutionRepository,
)
from app.schemas.workflow_action import (
    CreateFollowUpAppointmentRequest,
    CreatePatientTaskRequest,
    WorkflowActionExecuteRequest,
)
from app.services.appointment_service import (
    AppointmentService,
    is_retryable_transaction_error,
)
from app.services.audit_service import AuditService
from app.services.communication_draft_service import CommunicationDraftService
from app.services.patient_task_service import PatientTaskService
from app.workflow_actions.approval import ApprovedActionSubject, WorkflowActionGate
from app.workflow_actions.context import (
    ActionParameters,
    CommunicationDraftParameters,
    FollowUpAppointmentParameters,
    PatientTaskParameters,
    WorkflowActionContext,
    WorkflowActionOutcome,
)
from app.workflow_actions.dispatcher import ActionDispatcher
from app.workflow_actions.handlers import (
    CreateFollowUpAppointmentHandler,
    CreatePatientTaskHandler,
    GeneratePatientCommunicationDraftHandler,
)
from app.workflow_actions.identity import advisory_lock_keys, logical_action_idempotency_key
from app.workflow_actions.transitions import apply_status

logger = get_logger(__name__)

#: Suggested alternatives for a conflicting follow-up (AUD-029).
_ALTERNATIVE_SLOT_COUNT = 3
_ALTERNATIVE_STEP = timedelta(minutes=30)
_ALTERNATIVE_SEARCH_STEPS = 96  # two days of 30-minute steps


class WorkflowActionService:
    def __init__(self, session: Session, runtime: GraphRuntime) -> None:
        self._session = session
        self._executions = WorkflowActionExecutionRepository(session)
        self._appointment_rows = AppointmentRepository(session)
        self._tasks = PatientTaskRepository(session)
        self._drafts = CommunicationDraftRepository(session)
        self._audit = AuditService(session)
        self._gate = WorkflowActionGate(session, runtime)
        self._dispatcher = ActionDispatcher(
            [
                CreateFollowUpAppointmentHandler(
                    AppointmentService(session), self._appointment_rows
                ),
                CreatePatientTaskHandler(PatientTaskService(session)),
                GeneratePatientCommunicationDraftHandler(CommunicationDraftService(session)),
            ]
        )

    def authorize_execution(self, workflow_id: uuid.UUID, *, current_user: User) -> None:
        """Use the existing approval/ownership gate before HTTP cache replay."""
        self._gate.authorize_execution(workflow_id, current_user=current_user)

    @observed("action.request")
    def execute(
        self,
        workflow_id: uuid.UUID,
        request: WorkflowActionExecuteRequest,
        *,
        current_user: User,
    ) -> WorkflowActionExecution:
        subject = self._gate.authorize_execution(workflow_id, current_user=current_user)
        parameters = _parameters(request)
        _validate_parameters(parameters)
        action_type = request.action_type
        idempotency_key = logical_action_idempotency_key(
            action_type=action_type.value,
            parameters=_key_parameters(parameters),
        )
        self._lock(workflow_id, action_type, idempotency_key)

        input_metadata = _safe_input(parameters)
        # The approval gate recovers the origin from the checkpoint. Persist it
        # with the claimed execution, outside the logical idempotency hash, so
        # retries and recovery keep that trace rather than a later HTTP header.
        if subject.correlation_id is not None:
            input_metadata["correlation_id"] = subject.correlation_id

        execution, created = self._claim(
            subject,
            action_type=action_type,
            idempotency_key=idempotency_key,
            input_metadata=input_metadata,
            current_user=current_user,
        )
        if not created and execution.status is WorkflowActionStatus.SUCCEEDED:
            self._record_duplicate(execution, current_user=current_user)
            return execution
        if not created and execution.status is WorkflowActionStatus.FAILED:
            linked = self._linked_outcome(execution)
            if linked is not None:
                raise WorkflowActionExecutionError(
                    "A failed action execution already has a side effect."
                )
            apply_status(execution, WorkflowActionStatus.RUNNING)
        elif not created and execution.status is WorkflowActionStatus.RUNNING:
            linked = self._linked_outcome(execution)
            if linked is not None:
                self._mark_succeeded(execution, linked, current_user=current_user)
                return execution
        elif not created and execution.status is WorkflowActionStatus.PENDING:
            apply_status(execution, WorkflowActionStatus.RUNNING)

        if created:
            self._audit_workflow(
                AuditAction.WORKFLOW_ACTION_REQUESTED,
                execution,
                current_user=current_user,
            )
        self._audit_workflow(
            AuditAction.WORKFLOW_ACTION_STARTED,
            execution,
            current_user=current_user,
        )

        context = WorkflowActionContext(
            execution_id=execution.id,
            workflow_id=subject.workflow_id,
            encounter_id=subject.encounter_id,
            patient_id=subject.patient_id,
            assigned_doctor_id=subject.assigned_doctor_id,
            actor=current_user,
            parameters=parameters,
            correlation_id=execution.input_metadata.get("correlation_id"),
        )
        try:
            outcome = self._dispatcher.dispatch(action_type, context)
        except AppointmentOverlapError as exc:
            if not inspect(execution).persistent:
                raise
            try:
                self._mark_failed(
                    execution,
                    exc,
                    current_user=current_user,
                    alternatives=self._alternative_slots(subject.assigned_doctor_id, parameters),
                )
            except DBAPIError as failure:
                if not is_retryable_transaction_error(failure):
                    raise
                self._session.rollback()
                raise TransactionRetryableError() from failure
            return execution

        self._mark_succeeded(execution, outcome, current_user=current_user)
        return execution

    def list_executions(
        self,
        workflow_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
        current_user: User,
    ) -> tuple[list[WorkflowActionExecution], int]:
        self._gate.authorize_read(workflow_id, current_user=current_user)
        return self._executions.list_for_workflow(workflow_id, limit=limit, offset=offset)

    def _lock(
        self, workflow_id: uuid.UUID, action_type: WorkflowActionType, idempotency_key: str
    ) -> None:
        key1, key2 = advisory_lock_keys(str(workflow_id), action_type.value, idempotency_key)
        self._session.execute(
            text("SELECT pg_advisory_xact_lock(:key1, :key2)"),
            {"key1": key1, "key2": key2},
        )

    def _claim(
        self,
        subject: ApprovedActionSubject,
        *,
        action_type: WorkflowActionType,
        idempotency_key: str,
        input_metadata: dict[str, Any],
        current_user: User,
    ) -> tuple[WorkflowActionExecution, bool]:
        existing = self._executions.get_by_natural_key(
            workflow_id=subject.workflow_id,
            action_type=action_type,
            idempotency_key=idempotency_key,
        )
        if existing is not None:
            return existing, False
        try:
            with self._session.begin_nested():
                execution = self._executions.create(
                    workflow_id=subject.workflow_id,
                    encounter_id=subject.encounter_id,
                    patient_id=subject.patient_id,
                    action_type=action_type,
                    idempotency_key=idempotency_key,
                    input_metadata=input_metadata,
                    created_by_id=current_user.id,
                )
        except IntegrityError as exc:
            existing = self._executions.get_by_natural_key(
                workflow_id=subject.workflow_id,
                action_type=action_type,
                idempotency_key=idempotency_key,
            )
            if existing is None:
                raise WorkflowActionExecutionError() from exc
            return existing, False
        apply_status(execution, WorkflowActionStatus.RUNNING)
        return execution, True

    def _linked_outcome(self, execution: WorkflowActionExecution) -> WorkflowActionOutcome | None:
        if execution.action_type is WorkflowActionType.CREATE_FOLLOW_UP_APPOINTMENT:
            appointment = self._appointment_rows.get_by_action_execution_id(execution.id)
            if appointment is None:
                return None
            return WorkflowActionOutcome(resource_type="appointment", resource_id=appointment.id)
        if execution.action_type is WorkflowActionType.CREATE_PATIENT_TASK:
            task = self._tasks.get_by_action_execution_id(execution.id)
            if task is None:
                return None
            return WorkflowActionOutcome(resource_type="patient_task", resource_id=task.id)
        draft = self._drafts.get_by_action_execution_id(execution.id)
        if draft is None:
            return None
        return WorkflowActionOutcome(resource_type="communication_draft", resource_id=draft.id)

    def _mark_succeeded(
        self,
        execution: WorkflowActionExecution,
        outcome: WorkflowActionOutcome,
        *,
        current_user: User,
    ) -> None:
        if execution.status is not WorkflowActionStatus.SUCCEEDED:
            apply_status(execution, WorkflowActionStatus.SUCCEEDED)
        execution.result_metadata = {
            "resource_type": outcome.resource_type,
            "resource_id": str(outcome.resource_id),
        }
        execution.error_code = None
        execution.error_message = None
        self._audit_workflow(
            AuditAction.WORKFLOW_ACTION_SUCCEEDED,
            execution,
            current_user=current_user,
            extra={
                "resource_type": outcome.resource_type,
                "resource_id": str(outcome.resource_id),
            },
        )
        logger.info(
            "Workflow action succeeded (workflow_id=%s, action_execution_id=%s, "
            "encounter_id=%s, action_type=%s)",
            execution.workflow_id,
            execution.id,
            execution.encounter_id,
            execution.action_type.value,
        )

    def _alternative_slots(
        self, doctor_id: uuid.UUID, parameters: object
    ) -> list[tuple[datetime, datetime]]:
        """The doctor's next free slots of the requested length (AUD-029).

        A conflicting follow-up used to fail with no way forward. Searches in
        30-minute steps after the requested start, for up to two days, never in
        the past, and checks each candidate exactly as booking would.
        """

        if not isinstance(parameters, FollowUpAppointmentParameters):
            return []
        start, end = parameters.scheduled_start, parameters.scheduled_end
        duration = end - start
        if duration <= timedelta(0):
            return []
        now = datetime.now(start.tzinfo or UTC)
        found: list[tuple[datetime, datetime]] = []
        candidate = start
        for _ in range(_ALTERNATIVE_SEARCH_STEPS):
            candidate += _ALTERNATIVE_STEP
            if candidate < now:
                continue
            conflict = self._appointment_rows.find_overlapping(
                doctor_id=doctor_id, scheduled_start=candidate, scheduled_end=candidate + duration
            )
            if conflict is None:
                found.append((candidate, candidate + duration))
                if len(found) == _ALTERNATIVE_SLOT_COUNT:
                    break
        return found

    def _mark_failed(
        self,
        execution: WorkflowActionExecution,
        exc: AppointmentOverlapError,
        *,
        current_user: User,
        alternatives: list[tuple[datetime, datetime]] | None = None,
    ) -> None:
        apply_status(execution, WorkflowActionStatus.FAILED)
        execution.error_code = exc.error_code
        message = exc.message
        if alternatives:
            # Shown by the existing action panel as-is; the structured list is
            # in the response's ``alternative_slots``.
            message += " Next free times for this doctor: " + "; ".join(
                f"{begin:%d %b %Y %H:%M}-{finish:%H:%M} {begin:%Z}".rstrip()
                for begin, finish in alternatives
            )
        execution.error_message = message[:500]
        execution.result_metadata = (
            {
                "alternative_slots": [
                    {"scheduled_start": begin.isoformat(), "scheduled_end": finish.isoformat()}
                    for begin, finish in alternatives
                ]
            }
            if alternatives
            else {}
        )
        self._audit_workflow(
            AuditAction.WORKFLOW_ACTION_FAILED,
            execution,
            current_user=current_user,
            outcome=AuditOutcome.FAILURE,
            extra={"error_code": exc.error_code},
        )
        logger.info(
            "Workflow action failed (workflow_id=%s, action_execution_id=%s, "
            "encounter_id=%s, action_type=%s, error_code=%s)",
            execution.workflow_id,
            execution.id,
            execution.encounter_id,
            execution.action_type.value,
            exc.error_code,
        )

    def _record_duplicate(self, execution: WorkflowActionExecution, *, current_user: User) -> None:
        self._audit_workflow(
            AuditAction.WORKFLOW_ACTION_DUPLICATE_PREVENTED,
            execution,
            current_user=current_user,
        )
        logger.info(
            "Workflow action duplicate prevented (workflow_id=%s, action_execution_id=%s, "
            "encounter_id=%s, action_type=%s)",
            execution.workflow_id,
            execution.id,
            execution.encounter_id,
            execution.action_type.value,
        )

    def _audit_workflow(
        self,
        action: AuditAction,
        execution: WorkflowActionExecution,
        *,
        current_user: User,
        outcome: AuditOutcome = AuditOutcome.SUCCESS,
        extra: dict[str, Any] | None = None,
    ) -> None:
        metadata: dict[str, object] = {
            "encounter_id": str(execution.encounter_id),
            "action_type": execution.action_type.value,
            "action_execution_id": str(execution.id),
            "outcome": execution.status.value,
        }
        if extra:
            metadata.update(extra)
        self._audit.record(
            actor_id=current_user.id,
            action=action.value,
            entity_type="workflow",
            entity_id=execution.workflow_id,
            outcome=outcome,
            metadata=metadata,
            correlation_id=execution.input_metadata.get("correlation_id"),
        )


def _parameters(request: WorkflowActionExecuteRequest) -> ActionParameters:
    if isinstance(request, CreateFollowUpAppointmentRequest):
        return FollowUpAppointmentParameters(
            scheduled_start=request.scheduled_start,
            scheduled_end=request.scheduled_end,
            reason=request.reason,
        )
    if isinstance(request, CreatePatientTaskRequest):
        return PatientTaskParameters(
            title=request.title,
            description=request.description,
            due_at=request.due_at,
        )
    return CommunicationDraftParameters(
        communication_type=CommunicationDraftType(request.communication_type),
        subject=request.subject,
        body=request.body,
    )


def _key_parameters(parameters: object) -> dict[str, object]:
    if isinstance(parameters, FollowUpAppointmentParameters):
        return {
            "reason": parameters.reason,
            "scheduled_end": parameters.scheduled_end,
            "scheduled_start": parameters.scheduled_start,
        }
    if isinstance(parameters, PatientTaskParameters):
        return {
            "description": parameters.description,
            "due_at": parameters.due_at,
            "title": parameters.title,
        }
    if isinstance(parameters, CommunicationDraftParameters):
        return {
            "body": parameters.body,
            "communication_type": parameters.communication_type,
            "subject": parameters.subject,
        }
    raise WorkflowActionExecutionError()


def _safe_input(parameters: object) -> dict[str, Any]:
    if isinstance(parameters, FollowUpAppointmentParameters):
        return {
            "scheduled_start": parameters.scheduled_start.astimezone(UTC).isoformat(),
            "scheduled_end": parameters.scheduled_end.astimezone(UTC).isoformat(),
        }
    if isinstance(parameters, PatientTaskParameters):
        due_at = parameters.due_at.astimezone(UTC).isoformat() if parameters.due_at else None
        return {"due_at": due_at}
    if isinstance(parameters, CommunicationDraftParameters):
        return {"communication_type": parameters.communication_type.value}
    return {}


def _validate_parameters(parameters: object) -> None:
    if (
        isinstance(parameters, FollowUpAppointmentParameters)
        and parameters.scheduled_end <= parameters.scheduled_start
    ):
        raise InvalidSchedulingDataError("scheduled_end must be after scheduled_start.")

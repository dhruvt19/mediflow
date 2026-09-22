"""Unit tests for action identity, transitions, and the closed dispatcher."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.core.exceptions import InvalidStateTransitionError, WorkflowActionUnsupportedError
from app.models.enums import WorkflowActionStatus, WorkflowActionType
from app.workflow_actions.context import WorkflowActionContext, WorkflowActionOutcome
from app.workflow_actions.dispatcher import ActionDispatcher
from app.workflow_actions.identity import advisory_lock_keys, logical_action_idempotency_key
from app.workflow_actions.transitions import apply_status, assert_transition


class _Handler:
    def __init__(self, action_type: WorkflowActionType, *, error: Exception | None = None) -> None:
        self._action_type = action_type
        self.error = error
        self.calls = 0
        self.outcome = WorkflowActionOutcome(resource_type="patient_task", resource_id=uuid.uuid4())

    @property
    def action_type(self) -> WorkflowActionType:
        return self._action_type

    def execute(self, context: WorkflowActionContext) -> WorkflowActionOutcome:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.outcome


def _dispatcher() -> tuple[ActionDispatcher, dict[WorkflowActionType, _Handler]]:
    handlers = {member: _Handler(member) for member in WorkflowActionType}
    return ActionDispatcher(list(handlers.values())), handlers


def test_legal_transitions_and_terminal_success() -> None:
    assert_transition(WorkflowActionStatus.PENDING, WorkflowActionStatus.RUNNING)
    assert_transition(WorkflowActionStatus.RUNNING, WorkflowActionStatus.SUCCEEDED)
    assert_transition(WorkflowActionStatus.RUNNING, WorkflowActionStatus.FAILED)
    assert_transition(WorkflowActionStatus.FAILED, WorkflowActionStatus.RUNNING)
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(WorkflowActionStatus.SUCCEEDED, WorkflowActionStatus.RUNNING)
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(WorkflowActionStatus.SUCCEEDED, WorkflowActionStatus.FAILED)
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(WorkflowActionStatus.PENDING, WorkflowActionStatus.SUCCEEDED)
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(WorkflowActionStatus.PENDING, WorkflowActionStatus.FAILED)
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(WorkflowActionStatus.FAILED, WorkflowActionStatus.SUCCEEDED)
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(WorkflowActionStatus.RUNNING, WorkflowActionStatus.PENDING)


def test_apply_status_sets_timestamps() -> None:
    from app.models.workflow_action_execution import WorkflowActionExecution

    execution = WorkflowActionExecution(
        workflow_id=uuid.uuid4(),
        encounter_id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        action_type=WorkflowActionType.CREATE_PATIENT_TASK,
        status=WorkflowActionStatus.PENDING,
        idempotency_key="a" * 64,
        input_metadata={},
        result_metadata={},
        created_by_id=uuid.uuid4(),
    )
    apply_status(execution, WorkflowActionStatus.RUNNING)
    assert execution.started_at is not None
    assert execution.completed_at is None
    apply_status(execution, WorkflowActionStatus.FAILED)
    assert execution.completed_at is not None
    apply_status(execution, WorkflowActionStatus.RUNNING)
    assert execution.completed_at is None
    assert execution.error_code is None


def test_same_instant_in_another_offset_is_the_same_logical_action() -> None:
    end = datetime(2026, 5, 1, 10, 30, tzinfo=UTC)
    utc_start = datetime(2026, 5, 1, 10, 0, tzinfo=UTC)
    offset = timezone(timedelta(hours=5, minutes=30))
    local_start = datetime(2026, 5, 1, 15, 30, tzinfo=offset)
    parameters = {"reason": "Wound check", "scheduled_end": end}
    first = logical_action_idempotency_key(
        action_type="create_follow_up_appointment",
        parameters={**parameters, "scheduled_start": utc_start},
    )
    second = logical_action_idempotency_key(
        action_type="create_follow_up_appointment",
        parameters={**parameters, "scheduled_start": local_start},
    )
    changed = logical_action_idempotency_key(
        action_type="create_follow_up_appointment",
        parameters={**parameters, "scheduled_start": utc_start, "reason": "Different reason"},
    )
    assert first == second
    assert first != changed
    assert len(first) == 64


def test_advisory_lock_keys_are_stable_and_scoped() -> None:
    first = advisory_lock_keys("workflow-a", "create_patient_task", "abc")
    again = advisory_lock_keys("workflow-a", "create_patient_task", "abc")
    other = advisory_lock_keys("workflow-b", "create_patient_task", "abc")
    assert first == again
    assert first != other
    assert all(-(2**31) <= key <= 2**31 - 1 for key in first)


def test_dispatcher_invokes_only_the_registered_handler() -> None:
    dispatcher, handlers = _dispatcher()
    context = WorkflowActionContext(
        execution_id=uuid.uuid4(),
        workflow_id=uuid.uuid4(),
        encounter_id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        assigned_doctor_id=uuid.uuid4(),
        actor=None,  # type: ignore[arg-type]
        parameters=None,  # type: ignore[arg-type]
    )
    outcome = dispatcher.dispatch(WorkflowActionType.CREATE_PATIENT_TASK, context)
    assert outcome is handlers[WorkflowActionType.CREATE_PATIENT_TASK].outcome
    assert handlers[WorkflowActionType.CREATE_PATIENT_TASK].calls == 1
    assert handlers[WorkflowActionType.CREATE_FOLLOW_UP_APPOINTMENT].calls == 0
    assert handlers[WorkflowActionType.GENERATE_PATIENT_COMMUNICATION_DRAFT].calls == 0


def test_dispatcher_is_closed_and_does_not_swallow_handler_errors() -> None:
    present = [
        _Handler(member)
        for member in WorkflowActionType
        if member is not WorkflowActionType.CREATE_PATIENT_TASK
    ]
    with pytest.raises(ValueError, match="missing handlers"):
        ActionDispatcher(present)

    boom = ValueError("handler failed")
    handlers = [
        _Handler(WorkflowActionType.CREATE_FOLLOW_UP_APPOINTMENT),
        _Handler(WorkflowActionType.CREATE_PATIENT_TASK, error=boom),
        _Handler(WorkflowActionType.GENERATE_PATIENT_COMMUNICATION_DRAFT),
    ]
    dispatcher = ActionDispatcher(handlers)
    with pytest.raises(ValueError, match="handler failed"):
        dispatcher.dispatch(WorkflowActionType.CREATE_PATIENT_TASK, context=_unused_context())


def test_status_mutation_stays_behind_apply_status() -> None:
    import inspect

    from app.repositories import workflow_action_execution_repository as executions
    from app.schemas.workflow_action import (
        CreateFollowUpAppointmentRequest,
        CreatePatientTaskRequest,
        GenerateCommunicationDraftRequest,
    )
    from app.workflow_actions import handlers

    assert not hasattr(executions.WorkflowActionExecutionRepository, "update_status")
    repository_source = inspect.getsource(executions)
    assert repository_source.count("status=") == 1
    assert "WorkflowActionStatus.PENDING" in repository_source
    handler_source = inspect.getsource(handlers)
    assert "apply_status" not in handler_source
    assert ".status" not in handler_source
    for model in (
        CreateFollowUpAppointmentRequest,
        CreatePatientTaskRequest,
        GenerateCommunicationDraftRequest,
    ):
        assert "status" not in model.model_fields


def test_database_error_classification_ignores_message_text() -> None:
    from sqlalchemy.exc import IntegrityError, OperationalError

    from app.services.appointment_service import (
        is_appointment_overlap_violation,
        is_retryable_transaction_error,
    )

    class _DriverError(Exception):
        def __init__(self, sqlstate: str, constraint: str | None) -> None:
            super().__init__("current transaction is aborted")
            self.sqlstate = sqlstate
            self.diag = type("Diag", (), {"constraint_name": constraint})()

    overlap = IntegrityError(
        "INSERT",
        {},
        _DriverError("23P01", "ex_appointments_doctor_time_overlap"),
    )
    foreign_key = IntegrityError(
        "INSERT",
        {},
        _DriverError("23503", "fk_appointments_encounter_id_encounters"),
    )
    other_exclusion = IntegrityError("INSERT", {}, _DriverError("23P01", "some_other_exclusion"))
    assert is_appointment_overlap_violation(overlap) is True
    assert is_appointment_overlap_violation(foreign_key) is False
    assert is_appointment_overlap_violation(other_exclusion) is False

    aborted_message = OperationalError("SELECT 1", {}, _DriverError("23514", None))
    assert is_retryable_transaction_error(aborted_message) is False
    for sqlstate in ("40P01", "40001", "25P02"):
        assert is_retryable_transaction_error(
            OperationalError("SELECT 1", {}, _DriverError(sqlstate, None))
        )


def test_unknown_action_type_is_not_in_the_closed_set() -> None:
    assert "prescribe_medication" not in {member.value for member in WorkflowActionType}
    dispatcher, _handlers = _dispatcher()
    with pytest.raises(WorkflowActionUnsupportedError):
        dispatcher._handlers.clear()
        dispatcher.dispatch(WorkflowActionType.CREATE_PATIENT_TASK, _unused_context())


def _unused_context() -> WorkflowActionContext:
    return WorkflowActionContext(
        execution_id=uuid.uuid4(),
        workflow_id=uuid.uuid4(),
        encounter_id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        assigned_doctor_id=uuid.uuid4(),
        actor=None,  # type: ignore[arg-type]
        parameters=None,  # type: ignore[arg-type]
    )

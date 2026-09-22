"""Finite status transitions for a workflow action execution."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.exceptions import InvalidStateTransitionError
from app.models.enums import WorkflowActionStatus
from app.models.workflow_action_execution import WorkflowActionExecution

# ``failed -> running`` is the recovery retry. It is allowed only when the
# caller has already confirmed that no side effect row is linked to the
# execution. ``succeeded`` has no outgoing transition.
_ALLOWED: dict[WorkflowActionStatus, frozenset[WorkflowActionStatus]] = {
    WorkflowActionStatus.PENDING: frozenset({WorkflowActionStatus.RUNNING}),
    WorkflowActionStatus.RUNNING: frozenset(
        {WorkflowActionStatus.SUCCEEDED, WorkflowActionStatus.FAILED}
    ),
    WorkflowActionStatus.SUCCEEDED: frozenset(),
    WorkflowActionStatus.FAILED: frozenset({WorkflowActionStatus.RUNNING}),
}


def assert_transition(current: WorkflowActionStatus, target: WorkflowActionStatus) -> None:
    if target not in _ALLOWED[current]:
        raise InvalidStateTransitionError(
            f"Cannot transition workflow action from '{current.value}' to '{target.value}'."
        )


def apply_status(
    execution: WorkflowActionExecution,
    target: WorkflowActionStatus,
    *,
    now: datetime | None = None,
) -> None:
    """Move ``execution`` to ``target`` and maintain the timestamp columns."""

    assert_transition(execution.status, target)
    moment = now or datetime.now(UTC)
    execution.status = target
    if target is WorkflowActionStatus.RUNNING:
        execution.started_at = moment
        execution.completed_at = None
        execution.error_code = None
        execution.error_message = None
        return
    execution.completed_at = moment

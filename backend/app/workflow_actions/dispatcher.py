"""Closed registry from action type to handler. No domain rules live here."""

from __future__ import annotations

from typing import Protocol

from app.core.exceptions import WorkflowActionUnsupportedError
from app.core.observability import observed
from app.models.enums import WorkflowActionType
from app.workflow_actions.context import WorkflowActionContext, WorkflowActionOutcome


class WorkflowActionHandler(Protocol):
    @property
    def action_type(self) -> WorkflowActionType: ...

    def execute(self, context: WorkflowActionContext) -> WorkflowActionOutcome: ...


class ActionDispatcher:
    """Map a known action type to its handler and invoke it.

    Construction fails if any ``WorkflowActionType`` has no handler. A
    lookup miss at call time also fails closed.
    """

    def __init__(self, handlers: list[WorkflowActionHandler]) -> None:
        registry: dict[WorkflowActionType, WorkflowActionHandler] = {}
        for handler in handlers:
            if handler.action_type in registry:
                raise ValueError(f"Duplicate handler for {handler.action_type.value}.")
            registry[handler.action_type] = handler
        missing = [member.value for member in WorkflowActionType if member not in registry]
        if missing:
            raise ValueError(f"Action registry is missing handlers: {', '.join(missing)}.")
        self._handlers = registry

    @observed("action.execute")
    def dispatch(
        self, action_type: WorkflowActionType, context: WorkflowActionContext
    ) -> WorkflowActionOutcome:
        handler = self._handlers.get(action_type)
        if handler is None:
            raise WorkflowActionUnsupportedError()
        return handler.execute(context)

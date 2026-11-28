"""The session-bound workflow graph, behind the orchestration error policy.

Every graph call the orchestration services make goes through
:class:`WorkflowGraph`. Failures the user can act on - quota, a busy or slow
AI provider or search backend - keep their own typed 4xx/5xx status and safe
message; anything else becomes a :class:`WorkflowExecutionError`, never an
opaque 500 or a provider body (independent audit AUD-005).
"""

from __future__ import annotations

import uuid
from typing import Any

from langgraph.types import StateSnapshot

from app.core.exceptions import (
    KnowledgeBackendUnavailableError,
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
    LlmSchemaError,
    LlmTimeoutError,
    WorkflowExecutionError,
)
from app.core.observability import trace_scope
from app.core.traffic import ProviderInputTooLarge, TrafficRejected, TrafficUnavailable
from app.orchestration.runtime import GraphRuntime
from app.orchestration.state import WorkflowState

__all__ = ["WorkflowGraph"]

#: Traffic control refusals. Every graph call lets them through unchanged.
_TRAFFIC_FAILURES = (TrafficRejected, TrafficUnavailable, ProviderInputTooLarge)
#: Failures the user can act on (wait and retry, or fix configuration). They
#: carry safe messages and their own 502/503/504 status, never provider bodies.
_USER_ACTIONABLE_FAILURES = (
    LlmNotConfiguredError,
    LlmProviderError,
    LlmFatalProviderError,
    KnowledgeBackendUnavailableError,
)
_PASS_THROUGH = (*_TRAFFIC_FAILURES, *_USER_ACTIONABLE_FAILURES)
#: Regeneration calls the Documentation Agent directly, so its own typed
#: model failures (timeout, invalid structured output) also pass through.
_REGENERATION_PASS_THROUGH = (
    LlmNotConfiguredError,
    LlmProviderError,
    LlmFatalProviderError,
    LlmTimeoutError,
    LlmSchemaError,
    *_TRAFFIC_FAILURES,
)


class WorkflowGraph:
    """One request's graph runtime, with typed failures and safe translation."""

    def __init__(self, runtime: GraphRuntime) -> None:
        self._runtime = runtime

    def state(self, workflow_id: uuid.UUID) -> StateSnapshot:
        """The persisted workflow state; empty ``values`` when none exists."""

        try:
            return self._runtime.get_state(workflow_id=workflow_id)
        except _TRAFFIC_FAILURES:
            raise
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            raise WorkflowExecutionError() from exc

    def prepare(self, state: WorkflowState) -> dict[str, Any]:
        """Run a new workflow's AI steps with no request session bound (AUD-026)."""

        try:
            return self._runtime.prepare_generation(state)
        except _PASS_THROUGH:
            raise
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            raise WorkflowExecutionError() from exc

    def start(self, initial_state: WorkflowState, *, workflow_id: uuid.UUID) -> None:
        """Run a new workflow to the human-review interrupt (or its end)."""

        try:
            self._runtime.start(initial_state, workflow_id=workflow_id)
        except _PASS_THROUGH:
            # Quota, a busy/slow AI provider or search backend: a typed 4xx/5xx
            # with a safe message, not an opaque 500 (independent audit AUD-005).
            # The runtime already discarded the new thread, so a retry can start.
            raise
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            raise WorkflowExecutionError() from exc

    def resume(self, decision: str, *, workflow_id: uuid.UUID, correlation_id: str | None) -> None:
        """Resume the human-review interrupt with the reviewer's decision."""

        try:
            with trace_scope(correlation_id=correlation_id, workflow_id=str(workflow_id)):
                self._runtime.resume(decision, workflow_id=workflow_id)
        except _PASS_THROUGH:
            raise
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            raise WorkflowExecutionError() from exc

    def regenerate(self, state: WorkflowState) -> dict[str, Any]:
        """Run the Documentation Agent without consuming the review interrupt."""

        try:
            return dict(self._runtime.regenerate_documentation(state))
        except _REGENERATION_PASS_THROUGH:
            raise
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            raise WorkflowExecutionError() from exc

    def update_state(self, values: dict[str, Any], *, workflow_id: uuid.UUID) -> None:
        """Merge ``values`` into the checkpoint. Failures propagate unchanged."""

        self._runtime.update_state(values, workflow_id=workflow_id)

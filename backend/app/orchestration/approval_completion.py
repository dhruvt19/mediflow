"""The production workflow-action node: approval completes the workflow (AUD-037).

The graph's last node ran ``MockWorkflowActionService`` in production, which
recorded a "mocked" action in every approved workflow's checkpoint. Follow-up
actions (a follow-up appointment, a patient task, a communication draft) are
deliberately *not* automatic in MediFlow: the approving clinician chooses them
afterwards through the Workflow Action API, which executes each one exactly
once and records it in PostgreSQL.

So the honest production behaviour of this node is to complete the workflow
and say plainly that nothing ran automatically. The mock stays in
``app.orchestration.mocks`` for tests that exercise the graph in isolation.
"""

from __future__ import annotations

from app.orchestration.state import WorkflowActionResult, WorkflowState

APPROVAL_COMPLETION_SUMMARY = (
    "Draft approved. No action runs automatically; follow-up actions are offered to the "
    "approving clinician and executed only on their explicit request."
)


class ApprovalCompletionService:
    """Completes an approved workflow without performing any side effect."""

    def execute(self, state: WorkflowState) -> WorkflowActionResult:
        _ = state  # the completion is the same for every approved workflow
        return WorkflowActionResult(
            mock=False,
            action_taken="none",
            summary=APPROVAL_COMPLETION_SUMMARY,
        )

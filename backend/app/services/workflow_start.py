"""Starting a workflow for an encounter (Phase 3, AUD-026).

:meth:`WorkflowStart.new_state` and :meth:`WorkflowStart.prepare` run before
the request transaction, so the model is called with no transaction and no lock
held. :meth:`WorkflowStart.admit` and :meth:`WorkflowStart.run` then re-check
and run the graph in a short transaction. The orchestration service holds the
workflow lock and ends the read transaction between the two halves.
"""

from __future__ import annotations

import uuid
from typing import cast

from app.core.exceptions import (
    ConcurrentModificationError,
    IntakeRecordNotFoundError,
    InvalidStateTransitionError,
    WorkflowAlreadyExistsError,
)
from app.models.encounter import Encounter
from app.models.enums import AuditAction
from app.models.intake_record import IntakeRecord
from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.state import WorkflowStage, WorkflowState
from app.repositories.intake_record_repository import IntakeRecordRepository
from app.services.audit_service import AuditService
from app.services.encounter_service import ACTIVE_ENCOUNTER_STATUSES, EncounterService
from app.services.workflow_graph import WorkflowGraph
from app.services.workflow_persistence import WorkflowDraftPersistence
from app.services.workflow_views import is_real_draft

__all__ = ["WorkflowStart"]


class WorkflowStart:
    """Check, prepare and run a new workflow's graph for one encounter."""

    def __init__(
        self,
        *,
        graph: WorkflowGraph,
        encounters: EncounterService,
        intake_records: IntakeRecordRepository,
        audit: AuditService,
        persistence: WorkflowDraftPersistence,
    ) -> None:
        self._graph = graph
        self._encounters = encounters
        self._intake_records = intake_records
        self._audit = audit
        self._persistence = persistence

    def preconditions(
        self, encounter_id: uuid.UUID, *, current_user: User
    ) -> tuple[Encounter, IntakeRecord]:
        """The authorized, active encounter and its intake record."""

        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        if encounter.status not in ACTIVE_ENCOUNTER_STATUSES:
            raise InvalidStateTransitionError(
                "A workflow cannot be started for a completed or cancelled encounter."
            )
        intake_records, _ = self._intake_records.list_for_encounter(encounter_id, limit=1, offset=0)
        if not intake_records:
            raise IntakeRecordNotFoundError(
                "An intake record is required before a workflow can be started."
            )
        return encounter, intake_records[0]

    def new_state(
        self, encounter_id: uuid.UUID, *, current_user: User, correlation_id: str | None
    ) -> WorkflowState:
        """Validate (read-only) and build the state a new workflow starts from.

        A workflow that already exists fails fast here, before any model call.
        """

        encounter, intake_record = self.preconditions(encounter_id, current_user=current_user)
        workflow_id = compute_workflow_id(encounter_id)
        if self._graph.state(workflow_id).values:
            raise WorkflowAlreadyExistsError()
        return self.initial_state(
            workflow_id,
            encounter=encounter,
            intake_record=intake_record,
            current_user=current_user,
            correlation_id=correlation_id,
        )

    def prepare(self, state: WorkflowState) -> WorkflowState:
        """Run records retrieval, the knowledge search and the draft for ``state``."""

        prepared = self._graph.prepare(state)
        # ``prepared`` holds only WorkflowState keys (the preparer's PREPARED_KEYS).
        return WorkflowState(**cast(WorkflowState, {**state, **prepared}))

    def admit(
        self,
        workflow_id: uuid.UUID,
        *,
        encounter: Encounter,
        intake_record: IntakeRecord,
        current_user: User,
        correlation_id: str | None,
        prepared_state: WorkflowState | None,
    ) -> WorkflowState:
        """The state to run, re-checked under the workflow lock.

        A prepared state must have been made for this workflow from the intake
        record that is still current; otherwise another request changed it.
        """

        if self._graph.state(workflow_id).values:
            raise WorkflowAlreadyExistsError()
        if prepared_state is None:
            return self.initial_state(
                workflow_id,
                encounter=encounter,
                intake_record=intake_record,
                current_user=current_user,
                correlation_id=correlation_id,
            )
        if prepared_state.get("workflow_id") != str(workflow_id) or prepared_state.get(
            "intake_id"
        ) != str(intake_record.id):
            raise ConcurrentModificationError()
        return prepared_state

    def run(
        self,
        initial_state: WorkflowState,
        *,
        workflow_id: uuid.UUID,
        encounter_id: uuid.UUID,
        current_user: User,
    ) -> None:
        """Run the graph, record the first draft revision and audit the start."""

        self._graph.start(initial_state, workflow_id=workflow_id)

        started = self._graph.state(workflow_id)
        revision = self._persistence.persist_revision_from_snapshot(
            started, current_user=current_user
        )

        self._audit.record(
            correlation_id=initial_state["correlation_id"],
            actor_id=current_user.id,
            action=AuditAction.WORKFLOW_STARTED.value,
            entity_type="workflow",
            entity_id=workflow_id,
            metadata={"encounter_id": str(encounter_id)},
        )
        if is_real_draft((started.values or {}).get("documentation_context")):
            self._audit.record(
                correlation_id=initial_state["correlation_id"],
                actor_id=current_user.id,
                action=AuditAction.WORKFLOW_DRAFT_GENERATED.value,
                entity_type="workflow",
                entity_id=workflow_id,
                metadata={
                    "encounter_id": str(encounter_id),
                    "generation_attempt": 0,
                    "revision_id": str(revision.id) if revision is not None else None,
                },
            )

    @staticmethod
    def initial_state(
        workflow_id: uuid.UUID,
        *,
        encounter: Encounter,
        intake_record: IntakeRecord,
        current_user: User,
        correlation_id: str | None,
    ) -> WorkflowState:
        return WorkflowState(
            workflow_id=str(workflow_id),
            encounter_id=str(encounter.id),
            patient_id=str(encounter.patient_id),
            intake_id=str(intake_record.id),
            actor_id=str(current_user.id),
            clinical_document_id=None,
            # Checkpoints store the plain value string (see the WorkflowState note).
            current_stage=WorkflowStage.INTAKE.value,  # type: ignore[typeddict-item]
            human_review_decision=None,
            correlation_id=correlation_id or str(uuid.uuid4()),
            error=None,
            regeneration_attempt=0,
            reviewer_feedback=None,
            regeneration_limit_reached=False,
            current_revision_id=None,
        )

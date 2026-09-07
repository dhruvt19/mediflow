"""Phase 3 orchestration service: the boundary between the API layer and
LangGraph (spec Section 16).

    API -> WorkflowOrchestrationService -> GraphRuntime -> LangGraph -> Nodes
                                         -> EncounterService / AuditService

Authorization for every workflow operation is enforced here by delegating
to ``EncounterService.get_scoped_encounter()`` — the SAME choke point
Phase 2 uses for intake records and clinical documents (spec Section 25).
The graph itself is never treated as a public API surface and never
re-implements authorization; every entry point into the graph (start,
read, resume) re-authorizes through this service before touching
LangGraph.

WORKFLOW IDENTITY (spec Section 52.2, Option A): there is no
``workflow_executions`` table. ``workflow_id`` is derived deterministically
from ``encounter_id`` (see ``app.orchestration.identifiers``), and looking
up "which encounter does a given workflow belong to" is done by reading
the workflow's own persisted LangGraph state via the graph's public
``get_state()``/``invoke()`` API — never by querying LangGraph's internal
checkpoint tables directly.

CONCURRENCY (spec Sections 31, 55): observed, not assumed. A manual probe
against the real installed ``langgraph-checkpoint-postgres`` (see
``tests/test_orchestration_concurrency.py`` for the automated version)
proved that ``PostgresSaver`` provides NO mutual exclusion across two
concurrent ``graph.invoke(Command(resume=...))`` calls for the SAME
thread_id: both calls ran the human-review-to-completion path
independently to completion, producing two full, divergent checkpoint
chains for one workflow. LangGraph's checkpointer guarantees durable
persistence of whichever writes happen — it does not guarantee only one
concurrent caller "wins" a given interrupt. Because there is no
``workflow_executions`` row to pessimistically lock (Option A above), a
Postgres advisory lock scoped to the request's own transaction
(``pg_advisory_xact_lock``, keyed by ``workflow_id``) is used instead: the
second concurrent request blocks until the first request's transaction
commits, then re-reads the now-updated state and is cleanly rejected with
``WorkflowNotResumableError`` (409) rather than re-running the graph. See
``_with_workflow_lock`` below.
"""

from __future__ import annotations

import uuid

from langgraph.types import StateSnapshot
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.exceptions import (
    IntakeRecordNotFoundError,
    InvalidStateTransitionError,
    WorkflowAlreadyExistsError,
    WorkflowExecutionError,
    WorkflowNotFoundError,
    WorkflowNotResumableError,
    WorkflowRejectionReasonRequiredError,
)
from app.core.logging import get_logger
from app.models.enums import AuditAction
from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.runtime import GraphRuntime
from app.orchestration.state import ReviewDecision, WorkflowStage, WorkflowState
from app.repositories.intake_record_repository import IntakeRecordRepository
from app.schemas.workflow import HumanReviewRequestPublic, WorkflowPublic, WorkflowStatus
from app.services.audit_service import AuditService
from app.services.encounter_service import ACTIVE_ENCOUNTER_STATUSES, EncounterService

logger = get_logger(__name__)

_HUMAN_REVIEW_INTERRUPT_TYPE = "human_review_required"


class WorkflowOrchestrationService:
    """Use cases for starting, inspecting, and resuming Phase 3 workflows.

    NOTE ON TRANSACTION BOUNDARIES: this service's own SQLAlchemy writes
    are limited to audit events (via ``AuditService``, on the caller's
    existing session/transaction — see ``PatientService`` docstring for
    why mutating services never call ``session.commit()`` themselves).
    LangGraph's own checkpoint persistence is a *separate* transaction,
    committed internally by the PostgreSQL checkpointer on each
    ``invoke()`` call — it is not, and cannot be, coupled to the
    SQLAlchemy session's commit boundary (spec Section 53).
    """

    def __init__(self, session: Session, graph_runtime: GraphRuntime) -> None:
        self._session = session
        self._runtime = graph_runtime
        self._encounters = EncounterService(session)
        self._intake_records = IntakeRecordRepository(session)
        self._audit = AuditService(session)

    # --- start -----------------------------------------------------------

    def start_workflow(self, encounter_id: uuid.UUID, *, current_user: User) -> WorkflowPublic:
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
        intake_record = intake_records[0]

        workflow_id = compute_workflow_id(encounter_id)
        # Same check-then-act race as ``resume_workflow`` (spec Sections
        # 31, 55): two concurrent starts for the same encounter without an
        # ``Idempotency-Key`` are not otherwise serialized (that header is
        # optional — spec Section 32), so guard the "does it already
        # exist" check with the same advisory lock.
        self._acquire_workflow_lock(workflow_id)
        existing = self._safe_get_state(workflow_id)
        if existing.values:
            raise WorkflowAlreadyExistsError()

        initial_state = WorkflowState(
            workflow_id=str(workflow_id),
            encounter_id=str(encounter_id),
            patient_id=str(encounter.patient_id),
            intake_id=str(intake_record.id),
            actor_id=str(current_user.id),
            clinical_document_id=None,
            current_stage=WorkflowStage.INTAKE.value,
            human_review_decision=None,
            correlation_id=None,
            error=None,
        )

        try:
            self._runtime.start(initial_state, workflow_id=workflow_id)
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            logger.exception("Workflow start failed (workflow_id=%s)", workflow_id)
            raise WorkflowExecutionError() from exc

        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.WORKFLOW_STARTED.value,
            entity_type="workflow",
            entity_id=workflow_id,
            metadata={"encounter_id": str(encounter_id)},
        )

        return self._build_public(workflow_id, encounter_id=encounter_id)

    # --- read --------------------------------------------------------------

    def get_workflow(self, workflow_id: uuid.UUID, *, current_user: User) -> WorkflowPublic:
        snapshot = self._safe_get_state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()

        encounter_id = uuid.UUID(snapshot.values["encounter_id"])
        # Re-authorize on every read: a doctor must not be able to view
        # another doctor's workflow merely by guessing/incrementing a
        # workflow_id (spec Section 25 — explicit IDOR requirement).
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)

        return self._build_public(workflow_id, encounter_id=encounter_id, snapshot=snapshot)

    # --- resume ------------------------------------------------------------

    def resume_workflow(
        self,
        workflow_id: uuid.UUID,
        *,
        decision: ReviewDecision,
        rejection_reason: str | None,
        current_user: User,
    ) -> WorkflowPublic:
        # Serialize concurrent resume attempts for this workflow (spec
        # Sections 31, 55 — see the CONCURRENCY note in this module's
        # docstring for what was actually observed without this lock).
        self._acquire_workflow_lock(workflow_id)

        snapshot = self._safe_get_state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()

        encounter_id = uuid.UUID(snapshot.values["encounter_id"])
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)

        if not self._is_waiting_for_review(snapshot):
            raise WorkflowNotResumableError()

        if decision is ReviewDecision.REJECT and not (rejection_reason or "").strip():
            raise WorkflowRejectionReasonRequiredError()

        try:
            self._runtime.resume(decision.value, workflow_id=workflow_id)
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            logger.exception("Workflow resume failed (workflow_id=%s)", workflow_id)
            raise WorkflowExecutionError() from exc

        audit_metadata: dict[str, object] = {
            "encounter_id": str(encounter_id),
            "decision": decision.value,
        }
        if rejection_reason:
            audit_metadata["rejection_reason"] = rejection_reason.strip()
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value,
            entity_type="workflow",
            entity_id=workflow_id,
            metadata=audit_metadata,
        )

        updated_snapshot = self._safe_get_state(workflow_id)
        self._record_terminal_audit_event(
            updated_snapshot,
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            current_user=current_user,
        )

        # Unlike ``start_workflow`` (committed by ``IdempotencyService`` —
        # spec Section 32 deliberately keeps ``resume`` out of that HTTP
        # idempotency wrapper), this service owns its own commit here: it
        # both persists the audit events written above AND releases the
        # transaction-scoped advisory lock taken in
        # ``_acquire_workflow_lock`` so the next waiting request can
        # proceed and observe this resume's already-applied result.
        self._session.commit()

        return self._build_public(workflow_id, encounter_id=encounter_id, snapshot=updated_snapshot)

    # --- helpers -------------------------------------------------------

    def _acquire_workflow_lock(self, workflow_id: uuid.UUID) -> None:
        """Block until this request holds the exclusive right to resume
        ``workflow_id``.

        ``pg_advisory_xact_lock`` is transaction-scoped: it is released
        automatically when this request's session commits OR rolls back
        (including the implicit rollback ``get_db()`` triggers on
        ``session.close()`` if an error is raised before the explicit
        commit above), so no manual unlock/cleanup path is needed. The
        lock key is derived from ``workflow_id`` via ``hashtext`` (a
        stable, uniformly distributed 32-bit hash Postgres provides
        specifically for this "lock key from an identifier" use case) —
        no new table or column is required, consistent with the Section
        52.2 Option A decision.
        """

        self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": f"workflow-resume:{workflow_id}"},
        )

    def _safe_get_state(self, workflow_id: uuid.UUID) -> StateSnapshot:
        try:
            return self._runtime.get_state(workflow_id=workflow_id)
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            logger.exception("Workflow state lookup failed (workflow_id=%s)", workflow_id)
            raise WorkflowExecutionError() from exc

    @staticmethod
    def _is_waiting_for_review(snapshot: StateSnapshot) -> bool:
        return any(
            isinstance(item.value, dict) and item.value.get("type") == _HUMAN_REVIEW_INTERRUPT_TYPE
            for item in snapshot.interrupts
        )

    def _record_terminal_audit_event(
        self,
        snapshot: StateSnapshot,
        *,
        workflow_id: uuid.UUID,
        encounter_id: uuid.UUID,
        current_user: User,
    ) -> None:
        if snapshot.next:
            return  # workflow is still running / waiting — not terminal yet

        stage = (snapshot.values or {}).get("current_stage")
        if stage == WorkflowStage.REJECTED:
            action = AuditAction.WORKFLOW_REJECTED
        elif (snapshot.values or {}).get("error"):
            action = AuditAction.WORKFLOW_FAILED
        else:
            action = AuditAction.WORKFLOW_COMPLETED

        self._audit.record(
            actor_id=current_user.id,
            action=action.value,
            entity_type="workflow",
            entity_id=workflow_id,
            metadata={"encounter_id": str(encounter_id)},
        )

    def _build_public(
        self,
        workflow_id: uuid.UUID,
        *,
        encounter_id: uuid.UUID,
        snapshot: StateSnapshot | None = None,
    ) -> WorkflowPublic:
        if snapshot is None:
            snapshot = self._safe_get_state(workflow_id)

        status, pending_review_payload = self._map_status(snapshot)
        pending_review = None
        if pending_review_payload is not None:
            pending_review = HumanReviewRequestPublic(
                type=pending_review_payload["type"],
                workflow_id=uuid.UUID(pending_review_payload["workflow_id"]),
                encounter_id=uuid.UUID(pending_review_payload["encounter_id"]),
                clinical_document_id=(
                    uuid.UUID(pending_review_payload["clinical_document_id"])
                    if pending_review_payload.get("clinical_document_id")
                    else None
                ),
                message=pending_review_payload["message"],
            )

        values = snapshot.values or {}
        return WorkflowPublic(
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            status=status,
            current_stage=values.get("current_stage"),
            updated_at=snapshot.created_at,
            pending_review=pending_review,
        )

    @staticmethod
    def _map_status(snapshot: StateSnapshot) -> tuple[WorkflowStatus, dict | None]:
        values = snapshot.values or {}

        for item in snapshot.interrupts:
            if isinstance(item.value, dict) and item.value.get("type") == (
                _HUMAN_REVIEW_INTERRUPT_TYPE
            ):
                return WorkflowStatus.WAITING_FOR_HUMAN_REVIEW, item.value

        if values.get("error"):
            return WorkflowStatus.FAILED, None

        stage = values.get("current_stage")
        if stage == WorkflowStage.REJECTED:
            return WorkflowStatus.REJECTED, None

        if not snapshot.next:
            return WorkflowStatus.COMPLETED, None

        if stage is None:
            return WorkflowStatus.CREATED, None

        return WorkflowStatus.RUNNING, None

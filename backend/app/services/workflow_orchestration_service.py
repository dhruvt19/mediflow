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
from collections.abc import Callable

from langgraph.types import StateSnapshot
from sqlalchemy import text
from sqlalchemy.orm import Session

import app.db.session as app_db_session
from app.core.config import get_settings
from app.core.exceptions import (
    ClinicalDocumentNotFoundError,
    ConcurrentModificationError,
    IntakeRecordNotFoundError,
    InvalidStateTransitionError,
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
    LlmSchemaError,
    LlmTimeoutError,
    WorkflowAlreadyExistsError,
    WorkflowApproveNotAllowedError,
    WorkflowDraftInvalidError,
    WorkflowExecutionError,
    WorkflowNotFoundError,
    WorkflowNotResumableError,
    WorkflowRegenerateNotAllowedError,
    WorkflowRegenerationLimitReachedError,
    WorkflowRejectionReasonRequiredError,
)
from app.core.logging import get_logger
from app.core.observability import trace_scope
from app.core.traffic import ProviderInputTooLarge, TrafficRejected, TrafficUnavailable
from app.models.document_revision import DocumentRevision
from app.models.enums import AuditAction, ClinicalDocumentType, UserRole
from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.runtime import GraphRuntime
from app.orchestration.state import ReviewDecision, WorkflowStage, WorkflowState
from app.repositories.intake_record_repository import IntakeRecordRepository
from app.schemas.clinical_document import ClinicalDocumentCreate
from app.schemas.workflow import (
    DocumentationDraftPublic,
    DocumentationSectionPublic,
    DocumentRevisionPublic,
    HumanReviewRequestPublic,
    KnowledgeEvidencePublic,
    KnowledgePassagePublic,
    WorkflowPublic,
    WorkflowStatus,
)
from app.services.audit_service import AuditService
from app.services.clinical_document_service import ClinicalDocumentService
from app.services.document_revision_service import DocumentRevisionService
from app.services.encounter_service import ACTIVE_ENCOUNTER_STATUSES, EncounterService
from app.services.regeneration_policy import RegenerationPolicy

logger = get_logger(__name__)

_HUMAN_REVIEW_INTERRUPT_TYPE = "human_review_required"


class WorkflowOrchestrationService:
    """Use cases for starting, inspecting, and resuming Phase 3 workflows.

    NOTE ON TRANSACTION BOUNDARIES: ``start_workflow`` and
    ``resume_workflow`` (including regeneration) never call
    ``session.commit()``. Their caller owns the request transaction - over
    HTTP that is ``IdempotencyService.run``, which commits the domain rows,
    audit events and stored replay response together, and which also
    releases the transaction-scoped advisory lock at that commit. A direct
    caller must commit (or roll back) the session itself.

    One write is deliberately outside the request transaction: the audit
    event for a refused regeneration (limit reached) is committed in its own
    short transaction, because the refusal must stay audited while the
    request transaction - including any idempotency reservation - rolls
    back with the error.

    The read paths (``get_workflow``, ``list_revisions``) commit their own
    compensating writes; they are not idempotent mutations.

    Graph nodes read this session. Checkpoints stay on the process pool so a
    later process can read them after commit. A start that raises deletes
    that new thread first, so a rolled-back request does not leave one.
    Startup alone owns the library's schema setup; binding a request
    performs no DDL.
    """

    def __init__(
        self,
        session: Session,
        graph_runtime: GraphRuntime,
        *,
        regeneration_policy: RegenerationPolicy | None = None,
        audit_session_factory: Callable[[], Session] | None = None,
    ) -> None:
        self._session = session
        self._runtime = graph_runtime.for_session(session)
        self._audit_session_factory = audit_session_factory
        self._encounters = EncounterService(session)
        self._intake_records = IntakeRecordRepository(session)
        self._audit = AuditService(session)
        self._clinical_documents = ClinicalDocumentService(session)
        self._revisions = DocumentRevisionService(session)
        self._policy = regeneration_policy or RegenerationPolicy(
            get_settings().max_regeneration_attempts
        )

    # --- start -----------------------------------------------------------

    def authorize_encounter(self, encounter_id: uuid.UUID, *, current_user: User) -> None:
        """Check current encounter assignment without testing mutation state."""
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)

    def start_workflow(
        self,
        encounter_id: uuid.UUID,
        *,
        current_user: User,
        correlation_id: str | None = None,
    ) -> WorkflowPublic:
        """Checkpoint the origin request trace alongside the workflow identity.

        Non-HTTP callers may omit the trace and receive a generated identifier.
        Resume and recovery read this field from persisted state; they never
        replace it with the correlation header of a later request. Historical
        checkpoints without it remain readable without inventing an origin.
        """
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
            correlation_id=correlation_id or str(uuid.uuid4()),
            error=None,
            regeneration_attempt=0,
            reviewer_feedback=None,
            regeneration_limit_reached=False,
            current_revision_id=None,
        )

        try:
            self._runtime.start(initial_state, workflow_id=workflow_id)
        except (TrafficRejected, TrafficUnavailable, ProviderInputTooLarge):
            raise
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            raise WorkflowExecutionError() from exc

        started = self._safe_get_state(workflow_id)
        revision = self._persist_revision_from_snapshot(started, current_user=current_user)

        self._audit.record(
            correlation_id=initial_state["correlation_id"],
            actor_id=current_user.id,
            action=AuditAction.WORKFLOW_STARTED.value,
            entity_type="workflow",
            entity_id=workflow_id,
            metadata={"encounter_id": str(encounter_id)},
        )
        if _is_real_draft((started.values or {}).get("documentation_context")):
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

        return self._build_public(workflow_id, encounter_id=encounter_id)

    # --- read --------------------------------------------------------------

    def get_workflow(self, workflow_id: uuid.UUID, *, current_user: User) -> WorkflowPublic:
        snapshot = self._safe_get_state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()

        encounter_id = uuid.UUID(snapshot.values["encounter_id"])
        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        # Historical checkpoints may need compensating writes. Serialize their
        # check/create path too; simultaneous GETs must not create two documents.
        self._acquire_workflow_lock(workflow_id)
        snapshot = self._safe_get_state(workflow_id)
        dirty = False
        if self._needs_compensating_revision(snapshot):
            self._persist_revision_from_snapshot(snapshot, current_user=current_user)
            dirty = True
        if self._needs_compensating_persist(
            snapshot, current_user=current_user, encounter=encounter
        ):
            self._persist_approved_draft(
                snapshot, encounter_id=encounter.id, current_user=current_user
            )
            dirty = True
        if dirty:
            self._session.commit()
            snapshot = self._safe_get_state(workflow_id)

        return self._build_public(workflow_id, encounter_id=encounter_id, snapshot=snapshot)

    def get_workflow_for_encounter(
        self, encounter_id: uuid.UUID, *, current_user: User
    ) -> WorkflowPublic:
        """Read the workflow belonging to an encounter (one per encounter).

        Authorizes the encounter FIRST — before any workflow state is read —
        then delegates to ``get_workflow`` (which re-authorizes through the
        same choke point). A missing workflow and an unauthorized encounter
        are indistinguishable: both surface as ``WorkflowNotFoundError``
        (404, non-disclosing), consistent with the Phase 2 access policy.
        """

        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        return self.get_workflow(compute_workflow_id(encounter_id), current_user=current_user)

    # --- resume ------------------------------------------------------------

    def authorize_resume(
        self, workflow_id: uuid.UUID, *, current_user: User, decision: ReviewDecision
    ) -> None:
        """Authorize a replay without recovery writes or a state transition."""
        snapshot = self._safe_get_state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()
        encounter = self._encounters.get_scoped_encounter(
            uuid.UUID(snapshot.values["encounter_id"]), current_user=current_user
        )
        if decision is ReviewDecision.APPROVE and (
            current_user.role is not UserRole.DOCTOR
            or current_user.id != encounter.assigned_doctor_id
        ):
            raise WorkflowApproveNotAllowedError()

    def resume_workflow(
        self,
        workflow_id: uuid.UUID,
        *,
        decision: ReviewDecision,
        rejection_reason: str | None,
        current_user: User,
        regenerate: bool = False,
        expected_regeneration_attempt: int | None = None,
    ) -> WorkflowPublic:
        # Snapshot before the lock so a concurrent winner is detected as a
        # stale review cycle (CAS). Sequential retries after success read
        # the new attempt and are a new review action unless an
        # Idempotency-Key replays the HTTP request.
        pre_snapshot = self._safe_get_state(workflow_id)
        pre_latest = (
            self._revisions.latest_for_workflow(workflow_id) if pre_snapshot.values else None
        )
        pre_revision_id = pre_latest.id if pre_latest is not None else None

        self._acquire_workflow_lock(workflow_id)

        snapshot = self._safe_get_state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()

        encounter_id = uuid.UUID(snapshot.values["encounter_id"])
        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)

        if not self._is_waiting_for_review(snapshot):
            raise WorkflowNotResumableError()

        latest = self._revisions.latest_for_workflow(workflow_id)
        if (
            expected_regeneration_attempt is not None
            and (latest.generation_attempt if latest is not None else 0)
            != expected_regeneration_attempt
        ):
            raise ConcurrentModificationError()
        if (latest.id if latest is not None else None) != pre_revision_id:
            raise ConcurrentModificationError()

        if decision is ReviewDecision.REJECT and not (rejection_reason or "").strip():
            raise WorkflowRejectionReasonRequiredError()

        if decision is ReviewDecision.REJECT and regenerate:
            return self._regenerate_draft(
                workflow_id,
                snapshot=snapshot,
                encounter=encounter,
                rejection_reason=(rejection_reason or "").strip(),
                current_user=current_user,
            )

        if decision is ReviewDecision.APPROVE:
            if (
                current_user.role is not UserRole.DOCTOR
                or current_user.id != encounter.assigned_doctor_id
            ):
                raise WorkflowApproveNotAllowedError()
            self._persist_approved_draft(
                snapshot, encounter_id=encounter.id, current_user=current_user
            )

        try:
            with trace_scope(
                correlation_id=snapshot.values.get("correlation_id"),
                workflow_id=str(workflow_id),
            ):
                self._runtime.resume(decision.value, workflow_id=workflow_id)
        except (TrafficRejected, TrafficUnavailable, ProviderInputTooLarge):
            raise
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            raise WorkflowExecutionError() from exc

        audit_metadata: dict[str, object] = {
            "encounter_id": str(encounter_id),
            "decision": decision.value,
        }
        if rejection_reason:
            audit_metadata["rejection_reason"] = rejection_reason.strip()
        persisted_id = (self._safe_get_state(workflow_id).values or {}).get("clinical_document_id")
        if persisted_id:
            audit_metadata["clinical_document_id"] = persisted_id
        self._audit.record(
            correlation_id=snapshot.values.get("correlation_id"),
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

        # No commit here: the caller's commit persists these writes with the
        # stored replay response and releases the advisory lock, so a waiting
        # request observes this resume only once its response is replayable.
        return self._build_public(workflow_id, encounter_id=encounter_id, snapshot=updated_snapshot)

    def list_revisions(
        self,
        workflow_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
        current_user: User,
    ) -> tuple[list[DocumentRevisionPublic], int]:
        snapshot = self._safe_get_state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()
        encounter_id = uuid.UUID(snapshot.values["encounter_id"])
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        self._acquire_workflow_lock(workflow_id)
        snapshot = self._safe_get_state(workflow_id)
        if self._needs_compensating_revision(snapshot):
            self._persist_revision_from_snapshot(snapshot, current_user=current_user)
            self._session.commit()
        items, total = self._revisions.list_for_workflow(workflow_id, limit=limit, offset=offset)
        return [_revision_public(item) for item in items], total

    def _regenerate_draft(
        self,
        workflow_id: uuid.UUID,
        *,
        snapshot: StateSnapshot,
        encounter: object,
        rejection_reason: str,
        current_user: User,
    ) -> WorkflowPublic:
        if current_user.role is not UserRole.DOCTOR or current_user.id != getattr(
            encounter, "assigned_doctor_id", None
        ):
            raise WorkflowRegenerateNotAllowedError()

        values = dict(snapshot.values or {})
        latest = self._revisions.latest_for_workflow(workflow_id)
        current_attempt = latest.generation_attempt if latest is not None else 0
        encounter_id = uuid.UUID(str(values["encounter_id"]))
        previous_revision_id = latest.id if latest is not None else None

        try:
            self._policy.ensure_can_regenerate(current_attempt)
        except WorkflowRegenerationLimitReachedError:
            logger.info(
                "Regeneration limit reached (workflow_id=%s, encounter_id=%s, "
                "generation_attempt=%s, review_decision=reject)",
                workflow_id,
                encounter_id,
                current_attempt,
            )
            self._record_audit_in_own_transaction(
                correlation_id=values.get("correlation_id"),
                actor_id=current_user.id,
                action=AuditAction.WORKFLOW_REGENERATION_LIMIT_REACHED.value,
                entity_type="workflow",
                entity_id=workflow_id,
                metadata={
                    "encounter_id": str(encounter_id),
                    "generation_attempt": current_attempt,
                    "max_regeneration_attempts": self._policy.max_attempts,
                    "previous_revision_id": str(previous_revision_id)
                    if previous_revision_id
                    else None,
                    "feedback_present": True,
                },
            )
            raise

        self._audit.record(
            correlation_id=values.get("correlation_id"),
            actor_id=current_user.id,
            action=AuditAction.WORKFLOW_REGENERATION_REQUESTED.value,
            entity_type="workflow",
            entity_id=workflow_id,
            metadata={
                "encounter_id": str(encounter_id),
                "generation_attempt": current_attempt,
                "previous_revision_id": str(previous_revision_id) if previous_revision_id else None,
                "feedback_present": True,
            },
        )

        regen_state = dict(values)
        regen_state["reviewer_feedback"] = rejection_reason
        regen_state["regeneration_attempt"] = current_attempt
        if latest is not None:
            regen_state["documentation_context"] = _draft_dict_from_revision(latest)
        try:
            new_draft = self._runtime.regenerate_documentation(regen_state)
        except (
            LlmNotConfiguredError,
            LlmProviderError,
            LlmFatalProviderError,
            LlmTimeoutError,
            LlmSchemaError,
        ):
            raise
        except (TrafficRejected, TrafficUnavailable, ProviderInputTooLarge):
            raise
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            raise WorkflowExecutionError() from exc

        next_attempt = current_attempt + 1
        revision = self._revisions.persist_generated_draft(
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            generation_attempt=next_attempt,
            draft=dict(new_draft),
            source_revision_id=previous_revision_id,
            reviewer_feedback=rejection_reason,
            reviewer_id=current_user.id,
        )
        self._runtime.update_state(
            {
                "documentation_context": dict(new_draft),
                "regeneration_attempt": next_attempt,
                "reviewer_feedback": rejection_reason,
                "current_revision_id": str(revision.id),
            },
            workflow_id=workflow_id,
        )
        logger.info(
            "Regeneration completed (workflow_id=%s, encounter_id=%s, "
            "revision_id=%s, generation_attempt=%s, review_decision=reject)",
            workflow_id,
            encounter_id,
            revision.id if revision is not None else None,
            next_attempt,
        )
        self._audit.record(
            correlation_id=values.get("correlation_id"),
            actor_id=current_user.id,
            action=AuditAction.WORKFLOW_REGENERATION_COMPLETED.value,
            entity_type="workflow",
            entity_id=workflow_id,
            metadata={
                "encounter_id": str(encounter_id),
                "generation_attempt": next_attempt,
                "previous_revision_id": str(previous_revision_id) if previous_revision_id else None,
                "resulting_revision_id": str(revision.id) if revision is not None else None,
                "feedback_present": True,
            },
        )
        return self._build_public(
            workflow_id,
            encounter_id=encounter_id,
            snapshot=self._safe_get_state(workflow_id),
        )

    # --- helpers -------------------------------------------------------

    def _record_audit_in_own_transaction(self, **event: object) -> None:
        """Commit one audit event independently of the request transaction.

        For a refusal that must stay audited although the request (and any
        idempotency reservation in it) rolls back. If this commit fails, the
        error propagates: the refusal is not reported without its audit.
        """

        factory = self._audit_session_factory or app_db_session.SessionLocal
        session = factory()
        try:
            AuditService(session).record(**event)  # type: ignore[arg-type]
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _acquire_workflow_lock(self, workflow_id: uuid.UUID) -> None:
        """Block until this request holds the exclusive right to resume
        ``workflow_id``.

        ``pg_advisory_xact_lock`` is transaction-scoped: it is released
        automatically when this request's session commits OR rolls back
        (including the implicit rollback ``get_db()`` triggers on
        ``session.close()`` if an error is raised before the caller's
        commit), so no manual unlock/cleanup path is needed. The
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
        except (TrafficRejected, TrafficUnavailable, ProviderInputTooLarge):
            raise
        except Exception as exc:  # noqa: BLE001 - translated into a safe AppError below
            raise WorkflowExecutionError() from exc

    @staticmethod
    def _is_waiting_for_review(snapshot: StateSnapshot) -> bool:
        return any(
            isinstance(item.value, dict) and item.value.get("type") == _HUMAN_REVIEW_INTERRUPT_TYPE
            for item in snapshot.interrupts
        )

    def _needs_compensating_revision(self, snapshot: StateSnapshot) -> bool:
        values = snapshot.values or {}
        workflow_id = _uuid_or_none(values.get("workflow_id"))
        if workflow_id is None:
            return False
        if self._revisions.latest_for_workflow(workflow_id) is not None:
            return False
        return _is_real_draft(values.get("documentation_context"))

    def _persist_revision_from_snapshot(
        self,
        snapshot: StateSnapshot,
        *,
        current_user: User,
        source_revision_id: uuid.UUID | None = None,
        reviewer_feedback: str | None = None,
    ) -> DocumentRevision | None:
        values = snapshot.values or {}
        draft = values.get("documentation_context")
        if not _is_real_draft(draft):
            return None
        workflow_id = uuid.UUID(str(values["workflow_id"]))
        encounter_id = uuid.UUID(str(values["encounter_id"]))
        return self._revisions.persist_generated_draft(
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            generation_attempt=0,
            draft=draft if isinstance(draft, dict) else {},
            source_revision_id=source_revision_id,
            reviewer_feedback=reviewer_feedback,
            reviewer_id=current_user.id if reviewer_feedback else None,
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
            correlation_id=(snapshot.values or {}).get("correlation_id"),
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
        latest = self._revisions.latest_for_workflow(workflow_id)
        clinical_document_id = _uuid_or_none(values.get("clinical_document_id"))
        if latest is not None and latest.clinical_document_id is not None:
            clinical_document_id = latest.clinical_document_id
        documentation_draft = None
        knowledge_evidence = None
        if status is WorkflowStatus.WAITING_FOR_HUMAN_REVIEW:
            if latest is not None:
                documentation_draft = _draft_public(_draft_dict_from_revision(latest))
            else:
                documentation_draft = _draft_public(values.get("documentation_context"))
            knowledge_evidence = _knowledge_public(values.get("knowledge_context"))

        attempt = latest.generation_attempt if latest is not None else 0
        return WorkflowPublic(
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            status=status,
            current_stage=values.get("current_stage"),
            updated_at=snapshot.created_at,
            pending_review=pending_review,
            clinical_document_id=clinical_document_id,
            documentation_draft=documentation_draft,
            knowledge_evidence=knowledge_evidence,
            regeneration_attempt=attempt,
            max_regeneration_attempts=self._policy.max_attempts,
            regeneration_limit_reached=attempt >= self._policy.max_attempts,
            current_revision_id=latest.id if latest is not None else None,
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

    def _needs_compensating_persist(
        self, snapshot: StateSnapshot, *, current_user: User, encounter: object
    ) -> bool:
        if current_user.role is not UserRole.DOCTOR or current_user.id != getattr(
            encounter, "assigned_doctor_id", None
        ):
            return False
        if self._is_waiting_for_review(snapshot):
            return False
        values = snapshot.values or {}
        if values.get("human_review_decision") != ReviewDecision.APPROVE.value:
            return False
        if not _is_real_draft(values.get("documentation_context")):
            return False
        document_id = _uuid_or_none(values.get("clinical_document_id"))
        if document_id is None:
            return True
        try:
            document = self._clinical_documents.get_document(document_id, current_user=current_user)
        except ClinicalDocumentNotFoundError:
            return True
        return document.encounter_id != encounter.id

    def _persist_approved_draft(
        self, snapshot: StateSnapshot, *, encounter_id: uuid.UUID, current_user: User
    ) -> uuid.UUID:
        values = snapshot.values or {}
        workflow_id = uuid.UUID(str(values["workflow_id"]))
        latest = self._revisions.latest_for_workflow(workflow_id)
        draft = (
            _draft_dict_from_revision(latest)
            if latest is not None
            else values.get("documentation_context")
        )
        if not _is_real_draft(draft):
            raise WorkflowDraftInvalidError()

        existing_id = _uuid_or_none(values.get("clinical_document_id"))
        if existing_id is not None:
            try:
                document = self._clinical_documents.get_document(
                    existing_id, current_user=current_user
                )
            except ClinicalDocumentNotFoundError:
                document = None
            else:
                if document.encounter_id == encounter_id:
                    return document.id

        content = str(draft.get("content") or "").strip()
        if not content:
            raise WorkflowDraftInvalidError("The generated draft has no content to persist.")
        try:
            document_type = ClinicalDocumentType(str(draft.get("document_type") or "soap_note"))
        except ValueError as exc:
            raise WorkflowDraftInvalidError(
                "The generated draft has an invalid document type."
            ) from exc

        payload = ClinicalDocumentCreate(document_type=document_type, content=content)
        document = self._clinical_documents.create_document(
            encounter_id,
            payload,
            current_user=current_user,
            correlation_id=values.get("correlation_id"),
        )
        with trace_scope(correlation_id=values.get("correlation_id"), workflow_id=str(workflow_id)):
            self._runtime.update_state(
                {"clinical_document_id": str(document.id)}, workflow_id=workflow_id
            )
        revision = latest or self._revisions.latest_for_workflow(workflow_id)
        if revision is not None:
            self._revisions.link_clinical_document(revision, document.id)
        return document.id


def _is_real_draft(draft: object) -> bool:
    if not isinstance(draft, dict):
        return False
    if draft.get("mock") is True:
        return False
    content = str(draft.get("content") or "").strip()
    return bool(content)


def _uuid_or_none(value: object) -> uuid.UUID | None:
    if value is None or value == "":
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _draft_public(draft: object) -> DocumentationDraftPublic | None:
    if not isinstance(draft, dict) or draft.get("mock") is True:
        return None
    sections = []
    for item in draft.get("sections") or []:
        if not isinstance(item, dict):
            continue
        sections.append(
            DocumentationSectionPublic(
                name=str(item.get("name") or ""),
                text=str(item.get("text") or ""),
                provenance=str(item.get("provenance") or ""),
                citation_ids=[str(cid) for cid in item.get("citation_ids") or []],
                patient_source_ids=[str(sid) for sid in item.get("patient_source_ids") or []],
            )
        )
    return DocumentationDraftPublic(
        document_type=str(draft.get("document_type") or "soap_note"),
        content=str(draft.get("content") or ""),
        sections=sections,
        missing_information=[str(item) for item in draft.get("missing_information") or []],
        document_insufficient=bool(draft.get("document_insufficient")),
        prompt_version=draft.get("prompt_version"),
        llm_model=draft.get("llm_model"),
    )


def _knowledge_public(knowledge: object) -> KnowledgeEvidencePublic | None:
    if not isinstance(knowledge, dict) or knowledge.get("mock") is True:
        return KnowledgeEvidencePublic(evidence_found=False, query=None, passages=[])
    passages = []
    for item in knowledge.get("passages") or []:
        if not isinstance(item, dict) or not item.get("chunk_id"):
            continue
        passages.append(
            KnowledgePassagePublic(
                chunk_id=str(item.get("chunk_id")),
                document_id=str(item.get("document_id") or ""),
                title=str(item.get("title") or ""),
                section=str(item.get("section") or ""),
                version=str(item.get("version") or ""),
                source_reference=str(item.get("source_reference") or ""),
                final_rank=item.get("final_rank")
                if isinstance(item.get("final_rank"), int)
                else None,
            )
        )
    query = knowledge.get("query")
    return KnowledgeEvidencePublic(
        evidence_found=bool(knowledge.get("evidence_found")),
        query=str(query) if query else None,
        passages=passages,
    )


def _draft_dict_from_revision(revision: DocumentRevision) -> dict:
    payload = revision.structured_payload or {}
    return {
        "mock": False,
        "content": revision.content,
        "document_type": payload.get("document_type") or "soap_note",
        "sections": payload.get("sections") or [],
        "missing_information": payload.get("missing_information") or [],
        "document_insufficient": bool(payload.get("document_insufficient")),
        "claimed_facts": payload.get("claimed_facts") or [],
        "prompt_version": revision.prompt_version,
        "llm_model": revision.llm_model,
        "generation_attempt": revision.generation_attempt,
    }


def _revision_public(revision: DocumentRevision) -> DocumentRevisionPublic:
    payload = getattr(revision, "structured_payload", None) or {}
    sections = []
    for item in payload.get("sections") or []:
        if not isinstance(item, dict):
            continue
        sections.append(
            DocumentationSectionPublic(
                name=str(item.get("name") or ""),
                text=str(item.get("text") or ""),
                provenance=str(item.get("provenance") or ""),
                citation_ids=[str(cid) for cid in item.get("citation_ids") or []],
                patient_source_ids=[str(sid) for sid in item.get("patient_source_ids") or []],
            )
        )
    return DocumentRevisionPublic(
        id=revision.id,
        workflow_id=revision.workflow_id,
        encounter_id=revision.encounter_id,
        clinical_document_id=revision.clinical_document_id,
        version_number=revision.version_number,
        generation_attempt=revision.generation_attempt,
        content=revision.content,
        document_type=payload.get("document_type"),
        sections=sections,
        missing_information=[str(item) for item in payload.get("missing_information") or []],
        document_insufficient=bool(payload.get("document_insufficient")),
        prompt_version=revision.prompt_version,
        llm_model=revision.llm_model,
        source_revision_id=revision.source_revision_id,
        reviewer_feedback=revision.reviewer_feedback,
        reviewer_id=revision.reviewer_id,
        created_at=revision.created_at,
    )

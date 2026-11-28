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

from app.core.config import get_settings
from app.core.exceptions import (
    ConcurrentModificationError,
    WorkflowApproveNotAllowedError,
    WorkflowNotFoundError,
    WorkflowNotResumableError,
    WorkflowRegenerateNotAllowedError,
    WorkflowRejectionReasonRequiredError,
    WorkflowRejectNotAllowedError,
)
from app.models.enums import AuditAction
from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.runtime import GraphRuntime
from app.orchestration.state import ReviewDecision, WorkflowState
from app.repositories.intake_record_repository import IntakeRecordRepository
from app.repositories.workflow_review_decision_repository import (
    WorkflowReviewDecisionRepository,
)
from app.schemas.workflow import DocumentRevisionPublic, WorkflowPublic
from app.services.audit_service import AuditService
from app.services.clinical_document_service import ClinicalDocumentService
from app.services.document_revision_service import DocumentRevisionService
from app.services.encounter_service import EncounterService
from app.services.regeneration_policy import RegenerationPolicy
from app.services.workflow_graph import WorkflowGraph
from app.services.workflow_persistence import WorkflowDraftPersistence
from app.services.workflow_regeneration import PreparedRegeneration, WorkflowRegeneration
from app.services.workflow_start import WorkflowStart
from app.services.workflow_views import (
    is_assigned_doctor,
    is_waiting_for_review,
    revision_public,
    terminal_audit_action,
    workflow_public,
)

__all__ = ["PreparedRegeneration", "WorkflowOrchestrationService"]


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

    This class owns authorization, the workflow lock, the read transaction
    and the order of writes. The start (:mod:`app.services.workflow_start`)
    and regeneration (:mod:`app.services.workflow_regeneration`) use cases,
    the domain rows a checkpoint implies
    (:mod:`app.services.workflow_persistence`), graph calls and their error
    policy (:mod:`app.services.workflow_graph`) and the public views
    (:mod:`app.services.workflow_views`) are delegated.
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
        self._graph = WorkflowGraph(graph_runtime.for_session(session))
        self._audit_session_factory = audit_session_factory
        self._encounters = EncounterService(session)
        self._intake_records = IntakeRecordRepository(session)
        self._audit = AuditService(session)
        self._clinical_documents = ClinicalDocumentService(session)
        self._revisions = DocumentRevisionService(session)
        self._review_decisions = WorkflowReviewDecisionRepository(session)
        self._policy = regeneration_policy or RegenerationPolicy(
            get_settings().max_regeneration_attempts
        )

    # Collaborators are built on use, so they always work with this service's
    # current repositories and services rather than a copy taken at __init__.

    def _start(self) -> WorkflowStart:
        return WorkflowStart(
            graph=self._graph,
            encounters=self._encounters,
            intake_records=self._intake_records,
            audit=self._audit,
            persistence=self._persistence(),
        )

    def _persistence(self) -> WorkflowDraftPersistence:
        return WorkflowDraftPersistence(
            graph=self._graph,
            revisions=self._revisions,
            clinical_documents=self._clinical_documents,
        )

    def _regeneration(self) -> WorkflowRegeneration:
        return WorkflowRegeneration(
            graph=self._graph,
            revisions=self._revisions,
            audit=self._audit,
            policy=self._policy,
            audit_session_factory=self._audit_session_factory,
            release_read_transaction=self._release_read_transaction,
        )

    # --- start -----------------------------------------------------------

    def authorize_encounter(self, encounter_id: uuid.UUID, *, current_user: User) -> None:
        """Check current encounter assignment without testing mutation state."""
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)

    def prepare_start(
        self,
        encounter_id: uuid.UUID,
        *,
        current_user: User,
        correlation_id: str | None = None,
    ) -> WorkflowState:
        """Run a new workflow's AI steps before the request transaction (AUD-026).

        Authorizes and validates (read-only), ends the read transaction, then
        runs records retrieval, the knowledge search and the draft with no
        transaction and no lock held. The result is handed to
        :meth:`start_workflow`, which re-checks everything under the lock in a
        short transaction and runs the graph with these outputs. A workflow
        that already exists fails fast here, before any model call.
        """

        start = self._start()
        state = start.new_state(
            encounter_id, current_user=current_user, correlation_id=correlation_id
        )
        self._release_read_transaction()
        return start.prepare(state)

    def start_workflow(
        self,
        encounter_id: uuid.UUID,
        *,
        current_user: User,
        correlation_id: str | None = None,
        prepared_state: WorkflowState | None = None,
    ) -> WorkflowPublic:
        """Checkpoint the origin request trace alongside the workflow identity.

        Non-HTTP callers may omit the trace and receive a generated identifier.
        Resume and recovery read this field from persisted state; they never
        replace it with the correlation header of a later request. Historical
        checkpoints without it remain readable without inventing an origin.

        With ``prepared_state`` (from :meth:`prepare_start`) the graph reuses
        the prepared AI outputs, so this transaction never waits on a model
        (AUD-026). If the intake record changed since preparation the request
        is refused as a concurrent modification rather than drafted from
        stale input.
        """
        start = self._start()
        encounter, intake_record = start.preconditions(encounter_id, current_user=current_user)
        workflow_id = compute_workflow_id(encounter_id)
        # Same check-then-act race as ``resume_workflow`` (spec Sections
        # 31, 55): two concurrent starts for the same encounter without an
        # ``Idempotency-Key`` are not otherwise serialized (that header is
        # optional — spec Section 32), so guard the "does it already
        # exist" check with the same advisory lock.
        self._acquire_workflow_lock(workflow_id)
        initial_state = start.admit(
            workflow_id,
            encounter=encounter,
            intake_record=intake_record,
            current_user=current_user,
            correlation_id=correlation_id,
            prepared_state=prepared_state,
        )
        start.run(
            initial_state,
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            current_user=current_user,
        )
        return self._build_public(workflow_id, encounter_id=encounter_id)

    # --- read --------------------------------------------------------------

    def get_workflow(self, workflow_id: uuid.UUID, *, current_user: User) -> WorkflowPublic:
        snapshot = self._graph.state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()

        encounter_id = uuid.UUID(snapshot.values["encounter_id"])
        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        # A read never writes (BE-17). A checkpoint whose domain rows are
        # missing (a revision, or the document of an approved draft) is
        # reported, and repaired by the explicit ``reconcile_workflow`` call.
        persistence = self._persistence()
        needs_reconciliation = persistence.needs_compensating_revision(
            snapshot
        ) or persistence.needs_compensating_persist(
            snapshot, current_user=current_user, encounter=encounter
        )
        public = self._build_public(workflow_id, encounter_id=encounter_id, snapshot=snapshot)
        return public.model_copy(update={"needs_reconciliation": needs_reconciliation})

    def reconcile_workflow(self, workflow_id: uuid.UUID, *, current_user: User) -> WorkflowPublic:
        """Repair domain rows a checkpoint implies but the database lacks (BE-17).

        The compensating writes that used to happen on GET: a missing draft
        revision, and the clinical document of an approved draft (assigned
        doctor only, as before). Serialized by the workflow lock and
        idempotent - a second call finds nothing left to repair. The caller's
        request transaction commits the result.
        """

        snapshot = self._graph.state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()
        encounter_id = uuid.UUID(snapshot.values["encounter_id"])
        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        self._acquire_workflow_lock(workflow_id)
        snapshot = self._graph.state(workflow_id)
        persistence = self._persistence()
        if persistence.needs_compensating_revision(snapshot):
            persistence.persist_revision_from_snapshot(snapshot, current_user=current_user)
        if persistence.needs_compensating_persist(
            snapshot, current_user=current_user, encounter=encounter
        ):
            persistence.persist_approved_draft(
                snapshot, encounter_id=encounter.id, current_user=current_user
            )
        return self._build_public(
            workflow_id, encounter_id=encounter_id, snapshot=self._graph.state(workflow_id)
        )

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
        self,
        workflow_id: uuid.UUID,
        *,
        current_user: User,
        decision: ReviewDecision,
        regenerate: bool = False,
    ) -> None:
        """Authorize a replay without recovery writes or a state transition."""
        snapshot = self._graph.state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()
        encounter = self._encounters.get_scoped_encounter(
            uuid.UUID(snapshot.values["encounter_id"]), current_user=current_user
        )
        _require_review_rights(decision, regenerate, current_user, encounter)

    def resume_workflow(
        self,
        workflow_id: uuid.UUID,
        *,
        decision: ReviewDecision,
        rejection_reason: str | None,
        current_user: User,
        regenerate: bool = False,
        expected_regeneration_attempt: int | None = None,
        prepared_regeneration: PreparedRegeneration | None = None,
    ) -> WorkflowPublic:
        # Snapshot before the lock so a concurrent winner is detected as a
        # stale review cycle (CAS). Sequential retries after success read
        # the new attempt and are a new review action unless an
        # Idempotency-Key replays the HTTP request.
        pre_snapshot = self._graph.state(workflow_id)
        pre_latest = (
            self._revisions.latest_for_workflow(workflow_id) if pre_snapshot.values else None
        )
        pre_revision_id = pre_latest.id if pre_latest is not None else None

        self._acquire_workflow_lock(workflow_id)

        snapshot = self._graph.state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()

        encounter_id = uuid.UUID(snapshot.values["encounter_id"])
        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)

        if not is_waiting_for_review(snapshot):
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
        _require_review_rights(decision, regenerate, current_user, encounter)

        # The decision - with the reviewer's free-text reason - is a correctable
        # domain row; the audit events below reference it by id (AUD-050).
        review = self._review_decisions.record(
            workflow_id=workflow_id,
            encounter_id=encounter.id,
            revision_id=latest.id if latest is not None else None,
            decision=decision.value,
            regenerate=decision is ReviewDecision.REJECT and regenerate,
            reason=(rejection_reason or "").strip() or None,
            reviewer_id=current_user.id,
        )

        if decision is ReviewDecision.REJECT and regenerate:
            self._regeneration().regenerate(
                workflow_id,
                snapshot=snapshot,
                encounter=encounter,
                rejection_reason=(rejection_reason or "").strip(),
                current_user=current_user,
                review_decision_id=review.id,
                prepared=prepared_regeneration,
            )
            return self._build_public(
                workflow_id,
                encounter_id=encounter_id,
                snapshot=self._graph.state(workflow_id),
            )

        if decision is ReviewDecision.APPROVE:  # authorized by _require_review_rights
            self._persistence().persist_approved_draft(
                snapshot, encounter_id=encounter.id, current_user=current_user
            )

        self._graph.resume(
            decision.value,
            workflow_id=workflow_id,
            correlation_id=snapshot.values.get("correlation_id"),
        )

        audit_metadata: dict[str, object] = {
            "encounter_id": str(encounter_id),
            "decision": decision.value,
            "review_decision_id": str(review.id),
        }
        if review.reason:
            audit_metadata["reason_present"] = True
        persisted_id = (self._graph.state(workflow_id).values or {}).get("clinical_document_id")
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

        updated_snapshot = self._graph.state(workflow_id)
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
        snapshot = self._graph.state(workflow_id)
        if not snapshot.values:
            raise WorkflowNotFoundError()
        encounter_id = uuid.UUID(snapshot.values["encounter_id"])
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        # Read-only (BE-17): a missing revision is repaired by reconcile_workflow.
        items, total = self._revisions.list_for_workflow(workflow_id, limit=limit, offset=offset)
        return [revision_public(item) for item in items], total

    def prepare_regeneration(
        self,
        workflow_id: uuid.UUID,
        *,
        current_user: User,
        rejection_reason: str,
    ) -> PreparedRegeneration | None:
        """Generate a reject-and-regenerate draft before the transaction (AUD-026).

        Runs only the read-only checks needed to decide that a regeneration
        will happen, ends the read transaction, then calls the model with no
        transaction or lock held. ``None`` means there is nothing to prepare
        (not reviewable, not allowed, or over the regeneration limit): the
        resume itself then refuses with the right error and audit trail.
        """

        snapshot = self._graph.state(workflow_id)
        if not snapshot.values or not is_waiting_for_review(snapshot):
            return None
        values = dict(snapshot.values)
        encounter = self._encounters.get_scoped_encounter(
            uuid.UUID(str(values["encounter_id"])), current_user=current_user
        )
        if not is_assigned_doctor(current_user, encounter):
            return None
        return self._regeneration().prepare(
            workflow_id, values=values, rejection_reason=rejection_reason
        )

    # --- helpers -------------------------------------------------------

    def _release_read_transaction(self) -> None:
        """End the request's read-only transaction before a model call (AUD-026).

        Nothing may have been written yet: committing here only releases the
        snapshot (and any lock a read took), so no transaction stays open -
        "idle in transaction" - for the seconds a model takes. Writes at this
        point would be a programming error and are refused.
        """

        in_transaction = getattr(self._session, "in_transaction", None)
        if not callable(in_transaction) or not in_transaction():
            return
        if self._session.new or self._session.dirty or self._session.deleted:
            raise RuntimeError("Refusing to release a transaction that has pending writes.")
        self._session.commit()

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

    def _record_terminal_audit_event(
        self,
        snapshot: StateSnapshot,
        *,
        workflow_id: uuid.UUID,
        encounter_id: uuid.UUID,
        current_user: User,
    ) -> None:
        action = terminal_audit_action(snapshot)
        if action is None:
            return  # workflow is still running / waiting — not terminal yet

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
            snapshot = self._graph.state(workflow_id)
        return workflow_public(
            workflow_id,
            encounter_id=encounter_id,
            snapshot=snapshot,
            latest=self._revisions.latest_for_workflow(workflow_id),
            max_attempts=self._policy.max_attempts,
        )


def _require_review_rights(
    decision: ReviewDecision, regenerate: bool, user: User, encounter: object
) -> None:
    """Approve, reject and regenerate are clinical: the assigned doctor only (AUD-015)."""
    if is_assigned_doctor(user, encounter):
        return
    if decision is ReviewDecision.APPROVE:
        raise WorkflowApproveNotAllowedError()
    raise WorkflowRegenerateNotAllowedError() if regenerate else WorkflowRejectNotAllowedError()

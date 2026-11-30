"""Reject-and-regenerate for a workflow under human review (Phase 7, AUD-026).

The model call happens in :meth:`WorkflowRegeneration.prepare`, before the
request transaction opens and with no lock held. The request transaction then
checks that the prepared draft is still current and stores it
(:meth:`WorkflowRegeneration.regenerate`). The orchestration service owns
authorization, the workflow lock and the transaction around both steps.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from langgraph.types import StateSnapshot
from sqlalchemy.orm import Session

import app.db.session as app_db_session
from app.core.exceptions import (
    ConcurrentModificationError,
    WorkflowRegenerateNotAllowedError,
    WorkflowRegenerationLimitReachedError,
)
from app.core.logging import get_logger
from app.models.document_revision import DocumentRevision
from app.models.enums import AuditAction
from app.models.user import User
from app.orchestration.state import WorkflowState
from app.services.audit_service import AuditService
from app.services.document_revision_service import DocumentRevisionService
from app.services.regeneration_policy import RegenerationPolicy
from app.services.workflow_graph import WorkflowGraph
from app.services.workflow_views import draft_dict_from_revision, is_assigned_doctor

__all__ = ["PreparedRegeneration", "WorkflowRegeneration"]

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class PreparedRegeneration:
    """A regenerated draft made before the request transaction (AUD-026)."""

    source_revision_id: uuid.UUID | None
    source_attempt: int
    rejection_reason: str
    draft: dict[str, Any]


class WorkflowRegeneration:
    """Generate, verify and store a regenerated draft for one workflow request."""

    def __init__(
        self,
        *,
        graph: WorkflowGraph,
        revisions: DocumentRevisionService,
        audit: AuditService,
        policy: RegenerationPolicy,
        audit_session_factory: Callable[[], Session] | None,
        release_read_transaction: Callable[[], None],
    ) -> None:
        self._graph = graph
        self._revisions = revisions
        self._audit = audit
        self._policy = policy
        self._audit_session_factory = audit_session_factory
        self._release_read_transaction = release_read_transaction

    def prepare(
        self,
        workflow_id: uuid.UUID,
        *,
        values: dict[str, Any],
        rejection_reason: str,
    ) -> PreparedRegeneration | None:
        """Call the model for a reviewable workflow with no transaction held.

        The caller has already checked that the workflow awaits review and
        that the user may regenerate it. ``None`` means there is nothing to
        prepare (no reason given, or over the regeneration limit): the resume
        itself then refuses with the right error and audit trail.
        """

        reason = (rejection_reason or "").strip()
        if not reason:
            return None
        latest = self._revisions.latest_for_workflow(workflow_id)
        attempt = latest.generation_attempt if latest is not None else 0
        try:
            self._policy.ensure_can_regenerate(attempt)
        except WorkflowRegenerationLimitReachedError:
            return None
        source_revision_id = latest.id if latest is not None else None
        source_draft = draft_dict_from_revision(latest) if latest is not None else None
        self._release_read_transaction()
        draft = self.generate(
            values,
            latest=None,
            attempt=attempt,
            rejection_reason=reason,
            source_draft=source_draft,
        )
        return PreparedRegeneration(
            source_revision_id=source_revision_id,
            source_attempt=attempt,
            rejection_reason=reason,
            draft=dict(draft),
        )

    def regenerate(
        self,
        workflow_id: uuid.UUID,
        *,
        snapshot: StateSnapshot,
        encounter: object,
        rejection_reason: str,
        current_user: User,
        review_decision_id: uuid.UUID | None = None,
        prepared: PreparedRegeneration | None = None,
    ) -> None:
        """Store a regenerated draft as the next revision, under the request lock.

        A limit refusal is audited in its own committed transaction and then
        raised, so it stays recorded while the request rolls back.
        """

        if not is_assigned_doctor(current_user, encounter):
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
                    "review_decision_id": str(review_decision_id) if review_decision_id else None,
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
                "review_decision_id": str(review_decision_id) if review_decision_id else None,
            },
        )

        if prepared is not None:
            # Generated before this transaction opened (AUD-026). It must have
            # been made from the revision that is still current, with the same
            # feedback - otherwise another reviewer moved the draft on.
            if (
                prepared.source_revision_id != previous_revision_id
                or prepared.source_attempt != current_attempt
                or prepared.rejection_reason != rejection_reason
            ):
                raise ConcurrentModificationError()
            new_draft = prepared.draft
        else:
            new_draft = self.generate(
                values, latest=latest, attempt=current_attempt, rejection_reason=rejection_reason
            )
        self._store(
            workflow_id,
            values=values,
            encounter_id=encounter_id,
            new_draft=new_draft,
            current_attempt=current_attempt,
            previous_revision_id=previous_revision_id,
            rejection_reason=rejection_reason,
            current_user=current_user,
            review_decision_id=review_decision_id,
        )

    def generate(
        self,
        values: dict[str, Any],
        *,
        latest: DocumentRevision | None,
        attempt: int,
        rejection_reason: str,
        source_draft: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run the Documentation Agent with the reviewer's feedback."""

        regen_state = dict(values)
        regen_state["reviewer_feedback"] = rejection_reason
        regen_state["regeneration_attempt"] = attempt
        if latest is not None:
            regen_state["documentation_context"] = draft_dict_from_revision(latest)
        elif source_draft is not None:
            regen_state["documentation_context"] = source_draft
        # The checkpointed values are a WorkflowState; feedback is merged in.
        return self._graph.regenerate(cast(WorkflowState, regen_state))

    def _store(
        self,
        workflow_id: uuid.UUID,
        *,
        values: dict[str, Any],
        encounter_id: uuid.UUID,
        new_draft: dict[str, Any],
        current_attempt: int,
        previous_revision_id: uuid.UUID | None,
        rejection_reason: str,
        current_user: User,
        review_decision_id: uuid.UUID | None,
    ) -> None:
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
        self._graph.update_state(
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
                "review_decision_id": str(review_decision_id) if review_decision_id else None,
            },
        )

    def _record_audit_in_own_transaction(
        self,
        *,
        correlation_id: str | None,
        actor_id: uuid.UUID,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        metadata: dict[str, object],
    ) -> None:
        """Commit one audit event independently of the request transaction.

        For a refusal that must stay audited although the request (and any
        idempotency reservation in it) rolls back. If this commit fails, the
        error propagates: the refusal is not reported without its audit.
        """

        factory = self._audit_session_factory or app_db_session.SessionLocal
        session = factory()
        try:
            AuditService(session).record(
                correlation_id=correlation_id,
                actor_id=actor_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                metadata=metadata,
            )
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

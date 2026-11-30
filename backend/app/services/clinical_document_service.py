"""Clinical document business logic: the manual document lifecycle state
machine.

Confirmed Phase 2 decisions in effect here:
  * No separate ``approved`` state — ``finalized`` is the terminal
    "approved" state; the approval decision itself is recorded as an audit
    event (Section 10).
  * ``rejected -> drafted`` is allowed with no cap (Section 10 stop point).
  * A doctor may only act on documents belonging to an encounter they are
    assigned to — the same doctor is therefore both the drafter and the
    approver/rejecter of their own documents (Section 8 stop point).
  * Concurrent-transition safety (Section 11) is enforced via the
    optimistic ``version`` column: every transition is a
    ``WHERE version = :expected_version`` UPDATE; a losing concurrent
    request gets ``ConcurrentModificationError`` (409), never a silent
    overwrite.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.access_audit import note_access_denied
from app.core.exceptions import (
    ClinicalDocumentNotFoundError,
    ConcurrentModificationError,
    EncounterNotFoundError,
    InvalidStateTransitionError,
    RejectionReasonRequiredError,
)
from app.models.clinical_document import ClinicalDocument
from app.models.enums import AuditAction, ClinicalDocumentStatus, UserRole
from app.models.user import User
from app.repositories.clinical_document_repository import ClinicalDocumentRepository
from app.schemas.clinical_document import ClinicalDocumentCreate, ClinicalDocumentUpdate
from app.services.audit_service import AuditService
from app.services.encounter_service import ACTIVE_ENCOUNTER_STATUSES, EncounterService

# Explicit, centralized transition table (Phase 2 spec Section 11) — the
# only place valid clinical-document transitions are defined.
_ALLOWED_TRANSITIONS: dict[ClinicalDocumentStatus, set[ClinicalDocumentStatus]] = {
    ClinicalDocumentStatus.DRAFTED: {ClinicalDocumentStatus.PENDING_REVIEW},
    ClinicalDocumentStatus.PENDING_REVIEW: {
        ClinicalDocumentStatus.FINALIZED,
        ClinicalDocumentStatus.REJECTED,
    },
    ClinicalDocumentStatus.REJECTED: {ClinicalDocumentStatus.DRAFTED},
    ClinicalDocumentStatus.FINALIZED: set(),
}

#: Transitions still allowed after the encounter is completed or cancelled.
_CLOSED_ENCOUNTER_TRANSITIONS = frozenset(
    {ClinicalDocumentStatus.FINALIZED, ClinicalDocumentStatus.REJECTED}
)

_TRANSITION_AUDIT_ACTIONS: dict[ClinicalDocumentStatus, AuditAction] = {
    ClinicalDocumentStatus.PENDING_REVIEW: AuditAction.CLINICAL_DOCUMENT_SUBMITTED,
    ClinicalDocumentStatus.FINALIZED: AuditAction.CLINICAL_DOCUMENT_FINALIZED,
    ClinicalDocumentStatus.REJECTED: AuditAction.CLINICAL_DOCUMENT_REJECTED,
    ClinicalDocumentStatus.DRAFTED: AuditAction.CLINICAL_DOCUMENT_REOPENED,
}


class ClinicalDocumentService:
    """Use cases for authoring, reviewing, and finalizing/rejecting
    clinical documents.

    NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call
    ``session.commit()`` themselves — see ``PatientService`` docstring for
    why (Phase 2 spec Sections 15 and 18).
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._documents = ClinicalDocumentRepository(session)
        self._encounters = EncounterService(session)
        self._audit = AuditService(session)

    # --- creation / retrieval --------------------------------------------

    def authorize_encounter(self, encounter_id: uuid.UUID, *, current_user: User) -> None:
        """Check current encounter assignment without testing mutation state."""
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)

    def create_document(
        self,
        encounter_id: uuid.UUID,
        payload: ClinicalDocumentCreate,
        *,
        current_user: User,
        correlation_id: str | None = None,
    ) -> ClinicalDocument:
        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        if encounter.status not in ACTIVE_ENCOUNTER_STATUSES:
            raise InvalidStateTransitionError(
                "Clinical documents cannot be created for a completed or cancelled encounter."
            )

        document = self._documents.create(
            encounter_id=encounter.id,
            document_type=payload.document_type,
            content=payload.content,
            authored_by_id=current_user.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.CLINICAL_DOCUMENT_CREATED.value,
            correlation_id=correlation_id,
            entity_type="clinical_document",
            entity_id=document.id,
            metadata={
                "encounter_id": str(encounter.id),
                "document_type": payload.document_type.value,
            },
        )
        return document

    def get_document(self, document_id: uuid.UUID, *, current_user: User) -> ClinicalDocument:
        document = self._documents.get_by_id(document_id)
        if document is None:
            raise ClinicalDocumentNotFoundError()
        # Enforces the same doctor-assignment scoping via the parent
        # encounter; raises the same NotFound error for both "doesn't
        # exist" and "not yours" cases.
        try:
            self._encounters.get_scoped_encounter(document.encounter_id, current_user=current_user)
        except EncounterNotFoundError:
            # The document exists, so this is an out-of-scope denial; audit it
            # against the document the caller asked for (AUD-007).
            note_access_denied(
                actor_id=current_user.id,
                action=AuditAction.CLINICAL_DOCUMENT_ACCESS_DENIED,
                entity_type="clinical_document",
                entity_id=document.id,
            )
            raise
        return document

    def get_document_for_encounter(
        self,
        document_id: uuid.UUID,
        encounter_id: uuid.UUID,
        *,
        current_user: User,
    ) -> ClinicalDocument | None:
        """Authorize ``encounter_id`` first, then load a document only inside it.

        ``None`` means the id is not a document on that encounter. The query
        does not fetch a document that belongs somewhere else, so a missing id
        and an out-of-encounter id are the same result.
        """

        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        return self._documents.get_for_encounter(document_id, encounter_id)

    def list_for_encounter(
        self, encounter_id: uuid.UUID, *, limit: int, offset: int, current_user: User
    ) -> tuple[list[ClinicalDocument], int]:
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        return self._documents.list_for_encounter(encounter_id, limit=limit, offset=offset)

    def list_scoped(
        self,
        *,
        status: ClinicalDocumentStatus | None,
        limit: int,
        offset: int,
        current_user: User,
    ) -> tuple[list[ClinicalDocument], int]:
        """Cross-encounter document list (e.g. the pending-review queue).

        A doctor only ever receives documents on encounters assigned to
        them — the same assignment rule ``get_scoped_encounter`` enforces
        per resource, applied here at the query level. Admins are
        unscoped. Read-only; no audit event, consistent with every other
        list endpoint.
        """

        doctor_id = current_user.id if current_user.role is UserRole.DOCTOR else None
        return self._documents.list_scoped_by_status(
            status=status, doctor_id=doctor_id, limit=limit, offset=offset
        )

    # --- editing while drafted --------------------------------------------

    def update_content(
        self,
        document_id: uuid.UUID,
        payload: ClinicalDocumentUpdate,
        *,
        current_user: User,
    ) -> ClinicalDocument:
        document = self.get_document(document_id, current_user=current_user)
        if document.status is not ClinicalDocumentStatus.DRAFTED:
            raise InvalidStateTransitionError("A document can only be edited while drafted.")
        encounter = self._encounters.get_scoped_encounter(
            document.encounter_id, current_user=current_user
        )
        if encounter.status not in ACTIVE_ENCOUNTER_STATUSES:
            # AUD-045: creation was already refused on a closed encounter, but a
            # draft stayed editable after the visit was completed or cancelled.
            raise InvalidStateTransitionError(
                "A document cannot be edited after its encounter is completed or cancelled."
            )

        updated_ok = self._documents.update_content(
            document, content=payload.content, expected_version=payload.version
        )
        if not updated_ok:
            raise ConcurrentModificationError()

        self._session.refresh(document)
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.CLINICAL_DOCUMENT_UPDATED.value,
            entity_type="clinical_document",
            entity_id=document.id,
            metadata={},
        )
        return document

    # --- state transitions -------------------------------------------------

    def submit_for_review(
        self, document_id: uuid.UUID, expected_version: int, *, current_user: User
    ) -> ClinicalDocument:
        return self._transition(
            document_id,
            new_status=ClinicalDocumentStatus.PENDING_REVIEW,
            expected_version=expected_version,
            current_user=current_user,
        )

    def finalize(
        self, document_id: uuid.UUID, expected_version: int, *, current_user: User
    ) -> ClinicalDocument:
        return self._transition(
            document_id,
            new_status=ClinicalDocumentStatus.FINALIZED,
            expected_version=expected_version,
            current_user=current_user,
            reviewed_by_id=current_user.id,
        )

    def reject(
        self,
        document_id: uuid.UUID,
        expected_version: int,
        *,
        reason: str,
        current_user: User,
    ) -> ClinicalDocument:
        if not reason or not reason.strip():
            raise RejectionReasonRequiredError()

        return self._transition(
            document_id,
            new_status=ClinicalDocumentStatus.REJECTED,
            expected_version=expected_version,
            current_user=current_user,
            reviewed_by_id=current_user.id,
            rejection_reason=reason.strip(),
        )

    def reopen(
        self, document_id: uuid.UUID, expected_version: int, *, current_user: User
    ) -> ClinicalDocument:
        """rejected -> drafted. Confirmed unlimited, no cap (Section 10)."""

        return self._transition(
            document_id,
            new_status=ClinicalDocumentStatus.DRAFTED,
            expected_version=expected_version,
            current_user=current_user,
        )

    def _transition(
        self,
        document_id: uuid.UUID,
        *,
        new_status: ClinicalDocumentStatus,
        expected_version: int,
        current_user: User,
        reviewed_by_id: uuid.UUID | None = None,
        rejection_reason: str | None = None,
    ) -> ClinicalDocument:
        document = self.get_document(document_id, current_user=current_user)

        allowed = _ALLOWED_TRANSITIONS.get(document.status, set())
        if new_status not in allowed:
            raise InvalidStateTransitionError(
                f"Cannot transition clinical document from '{document.status.value}' to "
                f"'{new_status.value}'."
            )
        encounter = self._encounters.get_scoped_encounter(
            document.encounter_id, current_user=current_user
        )
        if (
            encounter.status not in ACTIVE_ENCOUNTER_STATUSES
            and new_status not in _CLOSED_ENCOUNTER_TRANSITIONS
        ):
            # AUD-045 (BE-26): once the visit is completed or cancelled the only
            # document work left is to conclude a review already in progress -
            # finalize or reject a pending document. Submitting new drafts or
            # reopening rejected ones would reopen a closed visit's record.
            raise InvalidStateTransitionError(
                "Only a document already pending review can be finalized or rejected "
                "after its encounter is completed or cancelled."
            )

        # Reopening clears any prior rejection reason; every other
        # transition leaves it untouched unless it's the rejection itself.
        next_rejection_reason = rejection_reason
        if new_status is ClinicalDocumentStatus.DRAFTED:
            next_rejection_reason = None
        elif new_status is not ClinicalDocumentStatus.REJECTED:
            next_rejection_reason = document.rejection_reason

        updated_ok = self._documents.apply_transition(
            document,
            new_status=new_status,
            expected_version=expected_version,
            reviewed_by_id=reviewed_by_id,
            rejection_reason=next_rejection_reason,
        )
        if not updated_ok:
            # Either a concurrent transition already moved this document
            # (the race guarded against by Section 11), or the caller sent
            # a stale version. Both are a 409 Conflict — the caller must
            # re-fetch and retry, never silently overwritten.
            raise ConcurrentModificationError()

        self._session.refresh(document)

        audit_action = _TRANSITION_AUDIT_ACTIONS[new_status]
        metadata: dict[str, object] = {"to": new_status.value}
        if rejection_reason:
            # The reason is clinical free text: it stays on the document row,
            # where it can be corrected; the append-only audit row only
            # records that one was given (AUD-050).
            metadata["reason_present"] = True

        self._audit.record(
            actor_id=current_user.id,
            action=audit_action.value,
            entity_type="clinical_document",
            entity_id=document.id,
            metadata=metadata,
        )
        return document

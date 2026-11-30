"""Counselling history business logic.

Records counselling conversations delivered to a patient and what was observed
about the patient's understanding. Nothing here infers, derives, or completes
any of it: a session is what a human said happened.

Authorization reuses the established patient boundary
(``app.services.patient_access``) for reads and writes. Corrections are
narrower still — only the person who recorded the session, or an admin, may
change it — because a counselling record is a signed account of a
conversation, and a third party silently rewriting it would destroy its value
as evidence.

Every mutation records an audit event on the caller's existing transaction and
never commits — see ``PatientService`` for why services do not commit.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.access_audit import note_access_denied
from app.core.exceptions import (
    CounsellingSessionNotFoundError,
    InvalidCounsellingDataError,
    PermissionDeniedError,
)
from app.models.counselling_session import CounsellingSession
from app.models.enums import AuditAction, CounsellingCategory
from app.models.user import User
from app.repositories.counselling_session_repository import CounsellingSessionRepository
from app.schemas.counselling_session import (
    CounsellingSessionCreate,
    CounsellingSessionUpdate,
)
from app.services.audit_service import AuditService
from app.services.optimistic_concurrency import require_expected_version, versioned_write
from app.services.patient_access import PatientAccessService
from app.services.record_ownership import may_edit_clinical_record
from app.services.reference_validation import ReferenceValidator


def validate_follow_up(follow_up_required: bool, follow_up_notes: str | None) -> None:
    """A flagged follow-up must say what is to be followed up on.

    Raised as a typed 400 rather than a Pydantic 422 because on an update the
    rule can only be evaluated against the *merged* row, which the payload
    alone cannot see. Mirrors the established ``InvalidSchedulingDataError``
    pattern.
    """

    if follow_up_required and not (follow_up_notes or "").strip():
        raise InvalidCounsellingDataError(
            "follow_up_notes is required when follow_up_required is true."
        )


#: Fields an update may not clear. They are NOT NULL on the model, so an
#: explicit ``null`` would surface as a database constraint failure rather than
#: a useful answer; rejecting it here keeps the error a typed 400. Everything
#: else on the session is nullable and may legitimately be cleared.
_REQUIRED_FIELDS = frozenset(
    {
        "topic",
        "category",
        "format",
        "session_date",
        "counsellor_id",
        "summary",
        "understanding",
    }
)


class CounsellingSessionService:
    """Use cases for recording and correcting a patient's counselling history."""

    def authorize_patient(self, patient_id: uuid.UUID, *, current_user: User) -> None:
        """Check patient visibility without generating, mutating, or auditing."""
        self._access.require_read(patient_id, current_user=current_user)

    def __init__(self, session: Session) -> None:
        self._session = session
        self._sessions = CounsellingSessionRepository(session)
        self._references = ReferenceValidator(session)
        self._access = PatientAccessService(session)
        self._audit = AuditService(session)

    def record_session(
        self, payload: CounsellingSessionCreate, *, current_user: User
    ) -> CounsellingSession:
        self._access.require_read(payload.patient_id, current_user=current_user)
        self._references.require_encounter_for_patient(
            payload.encounter_id, patient_id=payload.patient_id, linked_by=current_user
        )
        self._references.require_active_user(payload.counsellor_id)
        validate_follow_up(payload.follow_up_required, payload.follow_up_notes)

        counselling_session = self._sessions.create(
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            topic=payload.topic.strip(),
            category=payload.category,
            session_format=payload.format,
            session_date=payload.session_date,
            duration_minutes=payload.duration_minutes,
            counsellor_id=payload.counsellor_id,
            summary=payload.summary.strip(),
            understanding=payload.understanding,
            materials_provided=_trimmed(payload.materials_provided),
            follow_up_required=payload.follow_up_required,
            follow_up_notes=_trimmed(payload.follow_up_notes),
            recorded_by_id=current_user.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.COUNSELLING_SESSION_CREATED.value,
            entity_type="counselling_session",
            entity_id=counselling_session.id,
            metadata={
                "patient_id": str(payload.patient_id),
                "category": counselling_session.category.value,
                "understanding": counselling_session.understanding.value,
            },
        )
        return counselling_session

    def update_session(
        self,
        session_id: uuid.UUID,
        payload: CounsellingSessionUpdate,
        *,
        current_user: User,
    ) -> CounsellingSession:
        counselling_session = self._get_editable(session_id, current_user=current_user)
        require_expected_version(counselling_session, payload.version)
        changes = payload.populated_fields()
        if not changes:
            return counselling_session

        for field in _REQUIRED_FIELDS & changes.keys():
            if changes[field] is None:
                raise InvalidCounsellingDataError(f"'{field}' is required and cannot be cleared.")

        # The rule must be evaluated on the merged row: an update that turns on
        # follow_up_required may be relying on notes that are already stored.
        validate_follow_up(
            bool(changes.get("follow_up_required", counselling_session.follow_up_required)),
            changes.get("follow_up_notes", counselling_session.follow_up_notes),
        )

        if "topic" in changes:
            # Safe: a null `topic` was rejected above.
            changes["topic"] = changes["topic"].strip()
        if "summary" in changes:
            # Safe: a null `summary` was rejected above.
            changes["summary"] = changes["summary"].strip()
        for field in ("materials_provided", "follow_up_notes"):
            if field in changes:
                changes[field] = _trimmed(changes[field])
        if changes.get("counsellor_id") is not None:
            self._references.require_active_user(changes["counsellor_id"])

        with versioned_write():
            updated = self._sessions.update(counselling_session, changes)
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.COUNSELLING_SESSION_UPDATED.value,
            entity_type="counselling_session",
            entity_id=updated.id,
            metadata={"patient_id": str(updated.patient_id), "changed": sorted(changes)},
        )
        return updated

    def get_session(self, session_id: uuid.UUID, *, current_user: User) -> CounsellingSession:
        return self._get_visible(session_id, current_user=current_user)

    def list_sessions(
        self,
        *,
        patient_id: uuid.UUID,
        limit: int,
        offset: int,
        current_user: User,
        category: CounsellingCategory | None = None,
    ) -> tuple[list[CounsellingSession], int]:
        self._access.require_read(patient_id, current_user=current_user)
        return self._sessions.list_paginated(
            limit=limit, offset=offset, patient_id=patient_id, category=category
        )

    def _get_visible(self, session_id: uuid.UUID, *, current_user: User) -> CounsellingSession:
        counselling_session = self._sessions.get_by_id(session_id)
        if counselling_session is None:
            raise CounsellingSessionNotFoundError()
        if not self._access.may_read(counselling_session.patient_id, current_user=current_user):
            # Same shape as "does not exist": never confirm that an
            # unauthorized id names a real session. Audited (AUD-007).
            note_access_denied(
                actor_id=current_user.id,
                action=AuditAction.COUNSELLING_SESSION_ACCESS_DENIED,
                entity_type="counselling_session",
                entity_id=counselling_session.id,
            )
            raise CounsellingSessionNotFoundError()
        return counselling_session

    def _get_editable(self, session_id: uuid.UUID, *, current_user: User) -> CounsellingSession:
        """Return the session, but only to its recorder or an admin.

        A 403 (not a 404) is correct here and deliberately differs from the
        read path: by the time this runs the caller has proven they can see
        the session, so "you can see it but may not rewrite someone else's
        account of a conversation" is a role rule, not a disclosure.
        """

        counselling_session = self._get_visible(session_id, current_user=current_user)
        if not may_edit_clinical_record(
            current_user, recorded_by_id=counselling_session.recorded_by_id
        ):
            raise PermissionDeniedError(
                "Only the clinician who recorded this session, or an admin, may change it."
            )
        return counselling_session


def _trimmed(value: str | None) -> str | None:
    """Normalize an optional free-text field: trimmed, and ``None`` when empty."""

    if value is None:
        return None
    stripped = value.strip()
    return stripped or None

"""Loading and writing intake sessions for the interview use cases.

Every read is scoped to the interviewer (or an administrator), and every state
change passes the single transition gate and the optimistic version guard, so
each is enforced in exactly one place.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.core.exceptions import ConcurrentModificationError, IntakeSessionNotFoundError
from app.models.enums import PatientIntakeSessionStatus, UserRole
from app.models.patient_intake_session import PatientIntakeSession
from app.models.user import User
from app.repositories.patient_intake_session_repository import (
    PatientIntakeSessionRepository,
)
from app.services.intake_transitions import require_transition

__all__ = ["IntakeSessionStore"]


class IntakeSessionStore:
    """Scoped reads and version-guarded, policy-checked writes of intake sessions."""

    def __init__(self, sessions: PatientIntakeSessionRepository) -> None:
        self._sessions = sessions

    def get_scoped(self, session_id: uuid.UUID, *, current_user: User) -> PatientIntakeSession:
        """The session, if this user ran it or is an administrator."""

        record = self._sessions.get_by_id(session_id)
        if record is None:
            raise IntakeSessionNotFoundError()
        if record.created_by_id != current_user.id and current_user.role is not UserRole.ADMIN:
            # Same 404 as "does not exist": never confirm that an unauthorized
            # id names a real session.
            raise IntakeSessionNotFoundError()
        return record

    def write(
        self,
        record: PatientIntakeSession,
        *,
        expected_version: int,
        target: PatientIntakeSessionStatus,
        state: dict[str, Any],
        patient_id: uuid.UUID | None = None,
    ) -> None:
        """Validate the transition and apply it under optimistic concurrency.

        Every state-changing operation goes through here, so the transition
        policy and the version guard are each enforced in exactly one place.
        """

        require_transition(record.status, target)
        updated = self._sessions.update(
            record,
            expected_version=expected_version,
            status=target.value,
            state=state,
            patient_id=patient_id,
        )
        if not updated:
            raise ConcurrentModificationError(
                "This intake session was modified by another request. Reload and try again."
            )
        record.status = target
        record.version = expected_version + 1
        record.state = state
        if patient_id is not None:
            record.patient_id = patient_id

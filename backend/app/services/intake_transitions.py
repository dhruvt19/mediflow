"""The single authoritative intake transition policy (P1-11).

Every state-changing intake operation validates against
:data:`ALLOWED_INTAKE_TRANSITIONS` through :func:`require_transition`; there is
no second rule set. :func:`require_operation_allowed` is the separate
*precondition* check for actions that only make sense in certain states.
"""

from __future__ import annotations

from app.core.exceptions import InvalidIntakeStateError
from app.models.enums import PatientIntakeSessionStatus
from app.models.patient_intake_session import PatientIntakeSession

__all__ = [
    "ALLOWED_INTAKE_TRANSITIONS",
    "require_operation_allowed",
    "require_transition",
    "transition_allowed",
]

#: The single authoritative intake transition policy (P1-11). Every
#: state-changing operation validates against this table; there is no second
#: rule set. Self-transitions are permitted so a later step can *correct*
#: earlier data without moving the workflow backwards. Terminal states accept
#: nothing.
ALLOWED_INTAKE_TRANSITIONS: dict[
    PatientIntakeSessionStatus, frozenset[PatientIntakeSessionStatus]
] = {
    PatientIntakeSessionStatus.IDENTIFYING: frozenset(
        {
            PatientIntakeSessionStatus.IDENTIFYING,
            PatientIntakeSessionStatus.NEEDS_DEMOGRAPHICS,
            PatientIntakeSessionStatus.NEEDS_SYMPTOMS,
            PatientIntakeSessionStatus.ABANDONED,
        }
    ),
    PatientIntakeSessionStatus.NEEDS_DEMOGRAPHICS: frozenset(
        {
            PatientIntakeSessionStatus.NEEDS_DEMOGRAPHICS,
            PatientIntakeSessionStatus.NEEDS_SYMPTOMS,
            PatientIntakeSessionStatus.ABANDONED,
        }
    ),
    PatientIntakeSessionStatus.NEEDS_SYMPTOMS: frozenset(
        {
            PatientIntakeSessionStatus.NEEDS_SYMPTOMS,
            PatientIntakeSessionStatus.QUESTIONING,
            PatientIntakeSessionStatus.ABANDONED,
        }
    ),
    PatientIntakeSessionStatus.QUESTIONING: frozenset(
        {
            PatientIntakeSessionStatus.QUESTIONING,
            PatientIntakeSessionStatus.READY_FOR_REVIEW,
            PatientIntakeSessionStatus.ABANDONED,
        }
    ),
    PatientIntakeSessionStatus.READY_FOR_REVIEW: frozenset(
        {
            PatientIntakeSessionStatus.READY_FOR_REVIEW,
            PatientIntakeSessionStatus.COMPLETED,
            PatientIntakeSessionStatus.ABANDONED,
        }
    ),
    PatientIntakeSessionStatus.COMPLETED: frozenset(),
    PatientIntakeSessionStatus.ABANDONED: frozenset(),
}


def transition_allowed(
    current: PatientIntakeSessionStatus, target: PatientIntakeSessionStatus
) -> bool:
    """True when ``current -> target`` is declared by the policy."""

    return target in ALLOWED_INTAKE_TRANSITIONS[current]


def require_transition(
    current: PatientIntakeSessionStatus, target: PatientIntakeSessionStatus
) -> None:
    """The single state-transition gate.

    Session creation (``start_session``) and every state mutation
    (``_write_state``) validate through here and nowhere else, so
    ``ALLOWED_INTAKE_TRANSITIONS`` is genuinely the one transition policy.
    """

    if not transition_allowed(current, target):
        raise InvalidIntakeStateError(
            f"Intake session is '{current.value}' and cannot move to '{target.value}'."
        )


def require_operation_allowed(
    record: PatientIntakeSession, *allowed: PatientIntakeSessionStatus
) -> None:
    """Operation **precondition** - not a transition check.

    Some *actions* only make sense in certain states (answering a question
    while demographics are still missing, for instance). This rejects those
    without touching the transition policy; state *changes* are decided
    exclusively by :func:`require_transition`.
    """

    if record.status not in allowed:
        raise InvalidIntakeStateError(
            f"Intake session is '{record.status.value}' and cannot perform this step."
        )

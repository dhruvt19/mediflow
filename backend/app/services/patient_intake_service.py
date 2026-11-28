"""Patient intake workflow (Phase 11A).

Owns the five Phase 11A capabilities as one coherent interview:

    identification -> demographics -> symptom intake -> progressive questioning
        -> (history retrieval for a returning patient) -> completion

This is a state machine, not a conversation. Every transition is validated
against the single authoritative policy (:data:`ALLOWED_INTAKE_TRANSITIONS`),
written through a version-guarded update, persisted, and audited. Nothing is
held in memory between requests and nothing depends on conversational memory.

Authorization is enforced at the API boundary (RBAC dependencies) and at this
boundary (session ownership / patient care relationship). Repositories never
re-implement it. The patient id a caller supplies is never trusted without
matching it against the identity resolution the matcher produced.

LLM boundary: the LLM may word a question and may extract explicitly stated
facts for an allowlisted set of plan fields. It may never create a patient,
alter demographics, decide the next question, complete an intake, or introduce
a key into workflow state.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import (
    AmbiguousPatientMatchError,
    DemographicsRequiredError,
    InvalidIntakeStateError,
    InvalidStateTransitionError,
    PatientNotFoundError,
    PermissionDeniedError,
)
from app.core.logging import get_logger
from app.models.enums import AuditAction, PatientIntakeSessionStatus, UserRole
from app.models.patient import Patient
from app.models.patient_intake_session import PatientIntakeSession
from app.models.user import User
from app.repositories.intake_record_repository import IntakeRecordRepository
from app.repositories.patient_intake_session_repository import (
    PatientIntakeSessionRepository,
)
from app.repositories.patient_repository import PatientRepository
from app.schemas.patient_intake import (
    Demographics,
    IntakeAnswer,
    IntakeDecline,
    IntakeStartRequest,
    IntakeStateView,
    PatientHistory,
    PatientIdentity,
    PatientMatchResult,
    PatientMatchStatus,
    SymptomIntake,
    TransferIntakeToEncounterResponse,
)
from app.services.audit_service import AuditService
from app.services.encounter_service import ACTIVE_ENCOUNTER_STATUSES, EncounterService
from app.services.intake_interview import IntakeInterview
from app.services.intake_questioning import (
    AnswerInterpreter,
    DeterministicAnswerInterpreter,
    QuestionPlanner,
    QuestionSelector,
)
from app.services.intake_registration import IntakePatientRegistration
from app.services.intake_session_store import IntakeSessionStore
from app.services.intake_state_codec import IntakeStateCodec
from app.services.intake_transfer import IntakeTransfer, structured_fields_from_session
from app.services.intake_transitions import (
    ALLOWED_INTAKE_TRANSITIONS,
    require_operation_allowed,
    require_transition,
    transition_allowed,
)
from app.services.patient_history_service import (
    DEFAULT_ENCOUNTER_LIMIT,
    PatientHistoryService,
)
from app.services.patient_matching_service import PatientMatchingService

__all__ = ["ALLOWED_INTAKE_TRANSITIONS", "PatientIntakeService", "transition_allowed"]

logger = get_logger(__name__)

#: Stateless planner shared by the mutation paths and the view projection so
#: "what is missing" and "what comes next" can never disagree.
_PLANNER = QuestionPlanner()


class PatientIntakeService:
    """Use cases for the appointment/patient-intake workflow.

    NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call
    ``session.commit()`` themselves. The commit is owned by the caller's outer
    boundary (the API layer, via ``IdempotencyService.run``) so the idempotency
    placeholder, the intake mutation, the created patient and the audit events
    commit or roll back as one atomic unit.

    This class owns the interview's sequence and the authorization of each
    step. Delegated: patient registration and demographics
    (:mod:`app.services.intake_registration`), progressive questioning
    (:mod:`app.services.intake_interview`), the transfer onto a visit
    (:mod:`app.services.intake_transfer`), scoped reads and guarded writes
    (:mod:`app.services.intake_session_store`), the transition policy
    (:mod:`app.services.intake_transitions`) and the state codec
    (:mod:`app.services.intake_state_codec`).
    """

    def __init__(
        self,
        session: Session,
        *,
        question_selector: QuestionSelector | None = None,
        answer_interpreter: AnswerInterpreter | None = None,
    ) -> None:
        self._session = session
        self._sessions = PatientIntakeSessionRepository(session)
        self._patients = PatientRepository(session)
        self._intake_records = IntakeRecordRepository(session)
        self._encounters = EncounterService(session)
        self._audit = AuditService(session)
        self._matching = PatientMatchingService(session)
        self._history = PatientHistoryService(session)
        self._planner = _PLANNER
        self._codec = IntakeStateCodec(self._planner)
        self._store = IntakeSessionStore(self._sessions)
        self._registration = IntakePatientRegistration(
            store=self._store,
            codec=self._codec,
            patients=self._patients,
            matching=self._matching,
            audit=self._audit,
        )
        self._interview = IntakeInterview(
            store=self._store,
            codec=self._codec,
            questions=question_selector or QuestionSelector(self._planner),
            interpreter=answer_interpreter or DeterministicAnswerInterpreter(),
            audit=self._audit,
        )
        self._transfer = IntakeTransfer(
            sessions=self._sessions,
            intake_records=self._intake_records,
            audit=self._audit,
            codec=self._codec,
        )

    # -- 1. patient identification -------------------------------------

    def identify(self, identity: PatientIdentity, *, current_user: User) -> PatientMatchResult:
        result = self._matching.identify(identity)
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_MATCH_RESOLVED.value,
            entity_type="patient_search",
            entity_id=current_user.id,
            metadata={
                "status": result.status.value,
                "candidate_count": len(result.candidates),
            },
        )
        logger.info(
            "patient match resolved (status=%s, candidate_count=%s)",
            result.status.value,
            len(result.candidates),
        )
        return result

    # -- session lifecycle ----------------------------------------------

    def start_session(
        self,
        request: IntakeStartRequest,
        *,
        current_user: User,
        correlation_id: str | None = None,
    ) -> IntakeStateView:
        """Open an intake interview and move it to its first actionable state.

        ``correlation_id`` comes from the request-scoped
        ``correlation_id_middleware`` (``app.core.middleware``) so the session
        row can be tied to the request that created it. No new tracing system
        is introduced.
        """

        match = self._matching.identify(request.identity)
        resolved_by_user = request.resolved_patient_id is not None and any(
            candidate.patient_id == request.resolved_patient_id for candidate in match.candidates
        )
        if match.status is PatientMatchStatus.AMBIGUOUS and not resolved_by_user:
            # Ambiguous never silently becomes an existing patient. A human
            # must pick a candidate by id before the interview may continue.
            raise AmbiguousPatientMatchError(match.reason)

        flow = (
            "returning_patient"
            if match.status is PatientMatchStatus.MATCHED or resolved_by_user
            else "new_patient"
        )
        known: dict[str, object] = {"chief_concern": request.reason_for_visit}

        if match.status is PatientMatchStatus.MATCHED and request.demographics is not None:
            # Corrections to an existing patient's demographics are a distinct,
            # audited step - never a silent overwrite at intake start.
            raise InvalidIntakeStateError(
                "Demographics corrections are submitted through the demographics step."
            )

        patient_id: uuid.UUID | None = None
        if match.status is PatientMatchStatus.MATCHED:
            if request.resolved_patient_id is None:
                raise InvalidIntakeStateError(
                    "A returning-patient intake requires resolved_patient_id."
                )
            if request.resolved_patient_id != match.candidates[0].patient_id:
                raise PermissionDeniedError(
                    "resolved_patient_id does not match the identified patient."
                )
            patient_id = request.resolved_patient_id
        elif resolved_by_user:
            patient_id = request.resolved_patient_id
        elif request.demographics is not None:
            patient, _origin = self.register_patient(
                request.demographics, current_user=current_user
            )
            patient_id = patient.id
            known["demographics"] = request.demographics.model_dump(mode="json")

        # A patient record is only created once required demographics exist.
        status = (
            PatientIntakeSessionStatus.NEEDS_SYMPTOMS
            if patient_id is not None
            else PatientIntakeSessionStatus.NEEDS_DEMOGRAPHICS
        )
        # Creation is a transition like any other: the same policy decides it,
        # so there is exactly one transition mechanism in this service.
        require_transition(PatientIntakeSessionStatus.IDENTIFYING, status)

        record = self._sessions.create(
            status=status.value,
            correlation_id=correlation_id,
            state=self._codec.new_state(
                flow=flow,
                identity=request.identity,
                reason_for_visit=request.reason_for_visit,
                known=known,
            ),
            created_by_id=current_user.id,
            patient_id=patient_id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_SESSION_STARTED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={"flow": flow},
        )
        logger.info(
            "intake session started (session_id=%s, flow=%s, status=%s)",
            record.id,
            flow,
            status.value,
        )
        return self._codec.view(record, match=match)

    def register_patient(
        self, demographics: Demographics, *, current_user: User
    ) -> tuple[Patient, str]:
        """Create the patient for ``demographics``, or resolve to an existing one.

        Concurrency (P0-3): a transaction-scoped advisory lock on the canonical
        identity key is taken *before* the duplicate check, so two concurrent
        registrations of the same person cannot both pass the check-then-act
        window. The second request resolves to the patient the first one
        created instead of producing a second row.

        Returns the patient and how it was obtained: ``"created"`` or
        ``"reused"``.
        """

        return self._registration.register(demographics, current_user=current_user)

    # -- 2. demographics ------------------------------------------------

    def collect_demographics(
        self,
        session_id: uuid.UUID,
        demographics: Demographics,
        *,
        current_user: User,
    ) -> IntakeStateView:
        """Create the patient record, or correct an existing one.

        A new patient is created only here, once required demographics are
        present. A returning patient's demographics are updated in place and
        audited with the fields that actually changed.
        """

        return self._registration.collect_demographics(
            session_id, demographics, current_user=current_user
        )

    # -- 3. new-patient symptom intake -----------------------------------

    def record_symptoms(
        self, session_id: uuid.UUID, symptoms: SymptomIntake, *, current_user: User
    ) -> IntakeStateView:
        record = self._get_scoped_session(session_id, current_user=current_user)
        expected_version = record.version
        state = dict(record.state)
        state["known_information"] = {
            **state.get("known_information", {}),
            "symptom_intake": symptoms.model_dump(mode="json"),
        }
        self._store.write(
            record,
            expected_version=expected_version,
            target=PatientIntakeSessionStatus.QUESTIONING,
            state=state,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_SYMPTOMS_COLLECTED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={"symptom_count": len(symptoms.symptoms)},
        )
        return self._codec.view(record)

    # -- 4. progressive questioning --------------------------------------

    def next_question(self, session_id: uuid.UUID, *, current_user: User) -> IntakeStateView:
        """Return the question currently awaiting an answer, or issue the next one.

        Idempotent (P1-6): while a question is outstanding this returns it
        unchanged instead of advancing, so a network retry can never burn a
        question and skip to the next one.
        """

        return self._interview.next_question(session_id, current_user=current_user)

    def submit_answer(
        self, session_id: uuid.UUID, answer: IntakeAnswer, *, current_user: User
    ) -> IntakeStateView:
        return self._interview.submit_answer(session_id, answer, current_user=current_user)

    def decline_question(
        self,
        session_id: uuid.UUID,
        decline: IntakeDecline,
        *,
        current_user: User,
    ) -> IntakeStateView:
        """Record that a question was explicitly not answered.

        Declining is a decision, not a side effect (P1-7). The question is
        kept on record as skipped/unavailable, the interview stays in
        ``QUESTIONING`` while required information is missing, and the planner
        re-offers skipped *required* questions so there is always a recovery
        path. Nothing here can reach ``READY_FOR_REVIEW`` with missing
        required information.
        """

        return self._interview.decline_question(session_id, decline, current_user=current_user)

    # -- 5. returning-patient history ------------------------------------

    def get_history(
        self,
        session_id: uuid.UUID,
        *,
        current_user: User,
        encounter_limit: int = DEFAULT_ENCOUNTER_LIMIT,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> PatientHistory:
        record = self._get_scoped_session(session_id, current_user=current_user)
        if record.patient_id is None:
            raise PatientNotFoundError()
        history = self._history.get_history(
            record.patient_id,
            current_user=current_user,
            encounter_limit=encounter_limit,
            created_from=created_from,
            created_to=created_to,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_HISTORY_ACCESSED.value,
            entity_type="patient",
            entity_id=record.patient_id,
            metadata={"encounter_count": len(history.prior_encounters)},
        )
        return history

    # -- completion ------------------------------------------------------

    def complete(self, session_id: uuid.UUID, *, current_user: User) -> IntakeStateView:
        record = self._get_scoped_session(session_id, current_user=current_user)
        if record.status is PatientIntakeSessionStatus.COMPLETED:
            # Completion is idempotent: a retry returns the terminal state.
            return self._codec.view(record)
        require_operation_allowed(record, PatientIntakeSessionStatus.READY_FOR_REVIEW)
        if record.patient_id is None:
            raise DemographicsRequiredError(
                "An intake cannot complete without required demographics."
            )
        state = dict(record.state)
        known = dict(state.get("known_information") or {})
        if not self._planner.is_complete(known=known):
            raise InvalidIntakeStateError(
                "Required intake information is still missing; the interview is not sufficient."
            )
        state["completion_status"] = "completed"
        self._store.write(
            record,
            expected_version=record.version,
            target=PatientIntakeSessionStatus.COMPLETED,
            state=state,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_SESSION_COMPLETED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={"patient_id": str(record.patient_id)},
        )
        logger.info(
            "intake session completed (session_id=%s, patient_id=%s)",
            record.id,
            record.patient_id,
        )
        return self._codec.view(record)

    def transfer_to_encounter(
        self,
        session_id: uuid.UUID,
        encounter_id: uuid.UUID,
        *,
        current_user: User,
    ) -> TransferIntakeToEncounterResponse:
        """Create an encounter IntakeRecord from a completed interview.

        Completing the interview never does this. The caller must name the
        encounter. Cross-patient targets are refused. Replaying the same
        transfer returns the prior IntakeRecord without creating a second row.
        """

        if current_user.role is not UserRole.ADMIN:
            raise PermissionDeniedError(
                "Only an administrator can transfer a completed interview into encounter intake."
            )
        record = self._get_scoped_session(session_id, current_user=current_user)
        require_operation_allowed(record, PatientIntakeSessionStatus.COMPLETED)
        if record.patient_id is None:
            raise DemographicsRequiredError(
                "An intake cannot transfer without required demographics."
            )

        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        if encounter.patient_id != record.patient_id:
            raise PermissionDeniedError(
                "Refusing to transfer interview data onto a different patient's encounter."
            )
        if encounter.status not in ACTIVE_ENCOUNTER_STATUSES:
            raise InvalidStateTransitionError(
                "Intake cannot be recorded for a completed or cancelled encounter."
            )

        return self._transfer.transfer(
            record,
            encounter_id,
            encounter,
            patient_id=record.patient_id,
            current_user=current_user,
        )

    @staticmethod
    def _structured_fields_from_session(state: dict[str, Any]) -> dict[str, object]:
        return structured_fields_from_session(state)

    def abandon(self, session_id: uuid.UUID, *, current_user: User) -> IntakeStateView:
        """Explicitly close an interview. Never an accidental side effect."""

        record = self._get_scoped_session(session_id, current_user=current_user)
        if record.status is PatientIntakeSessionStatus.ABANDONED:
            return self._codec.view(record)
        state = dict(record.state)
        state["completion_status"] = "abandoned"
        self._store.write(
            record,
            expected_version=record.version,
            target=PatientIntakeSessionStatus.ABANDONED,
            state=state,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_SESSION_COMPLETED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={"outcome": "abandoned"},
        )
        return self._codec.view(record)

    # -- reads -----------------------------------------------------------

    def get_state(self, session_id: uuid.UUID, *, current_user: User) -> IntakeStateView:
        return self._codec.view(self._get_scoped_session(session_id, current_user=current_user))

    def latest_session_for_encounter(
        self, encounter_id: uuid.UUID, *, patient_id: uuid.UUID
    ) -> uuid.UUID | None:
        """The interview attached to a visit, so callers need not pass its id."""
        return self._sessions.latest_id_for_encounter(encounter_id, patient_id=patient_id)

    def attached_state_for_encounter(
        self, encounter_id: uuid.UUID, *, patient_id: uuid.UUID
    ) -> IntakeStateView | None:
        """Read the interview attached to a visit, whoever ran it.

        ``get_state`` is limited to the interviewer (or an admin), but the
        doctor caring for the patient reads the same visit: an admin usually
        runs the intake and the doctor opens the visit. The caller MUST have
        authorized read access to ``patient_id`` before calling this; the
        lookup itself is pinned to that patient and that visit.
        """
        session_id = self._sessions.latest_id_for_encounter(encounter_id, patient_id=patient_id)
        if session_id is None:
            return None
        record = self._sessions.get_by_id(session_id)
        if record is None or record.patient_id != patient_id:
            return None
        return self._codec.view(record)

    # -- internals -------------------------------------------------------

    def _get_scoped_session(
        self, session_id: uuid.UUID, *, current_user: User
    ) -> PatientIntakeSession:
        """The session, if this user ran it or is an administrator (404 otherwise)."""
        return self._store.get_scoped(session_id, current_user=current_user)

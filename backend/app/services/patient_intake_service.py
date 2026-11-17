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

from sqlalchemy.orm import Session

from app.core.exceptions import (
    AmbiguousPatientMatchError,
    ConcurrentModificationError,
    DemographicsRequiredError,
    DuplicatePatientError,
    IntakeSessionNotFoundError,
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
    DemographicsReview,
    IntakeAnswer,
    IntakeDecline,
    IntakeQuestion,
    IntakeStartRequest,
    IntakeState,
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
from app.services.intake_questioning import (
    PLAN_FIELDS,
    AnswerInterpreter,
    DeterministicAnswerInterpreter,
    QuestionPlanner,
    QuestionSelector,
)
from app.services.intake_service import REQUIRED_INTAKE_FIELDS, _compute_validation_status
from app.services.patient_history_service import (
    DEFAULT_ENCOUNTER_LIMIT,
    PatientHistoryService,
)
from app.services.patient_matching_service import PatientMatchingService

logger = get_logger(__name__)

#: Every demographic field the ``Patient`` model carries. Used to report what
#: is known, what is missing, and what just changed.
_DEMOGRAPHIC_FIELDS: tuple[str, ...] = (
    "first_name",
    "last_name",
    "date_of_birth",
    "sex",
    "phone_number",
    "email",
    "address",
)

#: The subset that must be present before a patient record may be created.
_REQUIRED_DEMOGRAPHIC_FIELDS: tuple[str, ...] = (
    "first_name",
    "last_name",
    "date_of_birth",
    "sex",
    "phone_number",
)

#: Keys that only their own workflow step may write. An ``AnswerInterpreter``
#: can never populate them, whatever it returns. The filter below cannot be the
#: thing that keeps them safe - they are not plan fields - so the invariant is
#: asserted explicitly at import time instead of being relied on silently.
_PROTECTED_STATE_KEYS = frozenset({"demographics", "symptom_intake", "chief_concern"})

if not PLAN_FIELDS.isdisjoint(_PROTECTED_STATE_KEYS):
    raise RuntimeError(
        "PLAN_FIELDS and _PROTECTED_STATE_KEYS overlap: a plan field would also be a "
        f"protected key ({sorted(PLAN_FIELDS & _PROTECTED_STATE_KEYS)}). Decide which "
        "wins before shipping - the answer must never be implicit."
    )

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

#: Stateless planner shared by the mutation paths and the view projection so
#: "what is missing" and "what comes next" can never disagree.
_PLANNER = QuestionPlanner()


def transition_allowed(
    current: PatientIntakeSessionStatus, target: PatientIntakeSessionStatus
) -> bool:
    """True when ``current -> target`` is declared by the policy."""

    return target in ALLOWED_INTAKE_TRANSITIONS[current]


class PatientIntakeService:
    """Use cases for the appointment/patient-intake workflow.

    NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call
    ``session.commit()`` themselves. The commit is owned by the caller's outer
    boundary (the API layer, via ``IdempotencyService.run``) so the idempotency
    placeholder, the intake mutation, the created patient and the audit events
    commit or roll back as one atomic unit.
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
        self._questions = question_selector or QuestionSelector(self._planner)
        self._interpreter = answer_interpreter or DeterministicAnswerInterpreter()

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
        self._require_transition(PatientIntakeSessionStatus.IDENTIFYING, status)

        record = self._sessions.create(
            status=status.value,
            correlation_id=correlation_id,
            state={
                "flow": flow,
                "identity": request.identity.model_dump(mode="json"),
                "reason_for_visit": request.reason_for_visit,
                "known_information": known,
                "questions_asked": [],
                "answers": [],
                "skipped_questions": [],
                "current_question": None,
                "completion_status": "in_progress",
            },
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
        return self._view(record, match=match)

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

        identity = PatientIdentity(
            first_name=demographics.first_name,
            last_name=demographics.last_name,
            date_of_birth=demographics.date_of_birth,
            phone_number=demographics.phone_number,
            email=demographics.email,
        )
        self._patients.acquire_identity_lock(
            last_name=demographics.last_name,
            date_of_birth=demographics.date_of_birth,
            phone_number=demographics.phone_number,
        )

        duplicates = self._matching.find_confirmed_duplicates(identity)
        if len(duplicates) == 1:
            # The same person is already registered - resolve to that record
            # instead of creating a second one.
            logger.info(
                "registration resolved to an existing patient (patient_id=%s)", duplicates[0].id
            )
            return duplicates[0], "reused"
        if len(duplicates) > 1:
            raise DuplicatePatientError(
                "More than one existing patient has these identifying details; "
                "manual resolution is required before registration."
            )

        patient = self._patients.create(
            first_name=demographics.first_name,
            last_name=demographics.last_name,
            date_of_birth=demographics.date_of_birth,
            sex=demographics.sex,
            phone_number=demographics.phone_number,
            email=demographics.email,
            address=demographics.address,
            created_by_id=current_user.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_CREATED.value,
            entity_type="patient",
            entity_id=patient.id,
        )
        return patient, "created"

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

        record = self._get_scoped_session(session_id, current_user=current_user)
        expected_version = record.version
        state = dict(record.state)
        creating_patient = record.patient_id is None
        if creating_patient:
            prior: dict[str, object] = {}
            patient, origin = self.register_patient(demographics, current_user=current_user)
            target = PatientIntakeSessionStatus.NEEDS_SYMPTOMS
        else:
            existing = self._patients.get_by_id(record.patient_id)
            if existing is None:
                raise PatientNotFoundError()
            prior = self._demographic_snapshot(existing)
            patient = self._patients.update(
                existing,
                first_name=demographics.first_name,
                last_name=demographics.last_name,
                date_of_birth=demographics.date_of_birth,
                sex=demographics.sex,
                phone_number=demographics.phone_number,
                email=demographics.email,
                address=demographics.address,
            )
            origin = "updated"
            self._audit.record(
                actor_id=current_user.id,
                action=AuditAction.PATIENT_UPDATED.value,
                entity_type="patient",
                entity_id=patient.id,
                metadata={"source": "intake_demographics_review"},
            )
            # A demographics correction never moves the workflow backwards.
            target = record.status

        supplied = demographics.model_dump(mode="json")
        state["known_information"] = {
            **state.get("known_information", {}),
            "demographics": supplied,
        }
        state["demographics_review"] = self._demographic_changes(prior, supplied)
        self._write_state(
            record,
            expected_version=expected_version,
            target=target,
            state=state,
            patient_id=patient.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_DEMOGRAPHICS_COLLECTED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={"patient_id": str(patient.id), "origin": origin},
        )
        return self._view(record)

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
        self._write_state(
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
        return self._view(record)

    # -- 4. progressive questioning --------------------------------------

    def next_question(self, session_id: uuid.UUID, *, current_user: User) -> IntakeStateView:
        """Return the question currently awaiting an answer, or issue the next one.

        Idempotent (P1-6): while a question is outstanding this returns it
        unchanged instead of advancing, so a network retry can never burn a
        question and skip to the next one.
        """

        record = self._get_scoped_session(session_id, current_user=current_user)
        self._require_operation_allowed(
            record,
            PatientIntakeSessionStatus.QUESTIONING,
            PatientIntakeSessionStatus.READY_FOR_REVIEW,
        )
        state = dict(record.state)
        if state.get("current_question"):
            return self._view(record)

        question = self._select_question(state)
        if question is None:
            # The planner only returns None when every required field is
            # present, so this is a genuine completion of the interview.
            state["current_question"] = None
            state["completion_status"] = "ready_for_review"
            self._write_state(
                record,
                expected_version=record.version,
                target=PatientIntakeSessionStatus.READY_FOR_REVIEW,
                state=state,
            )
            return self._view(record)

        state["current_question"] = question.model_dump(mode="json")
        state["questions_asked"] = [
            *state.get("questions_asked", []),
            question.model_dump(mode="json"),
        ]
        state["completion_status"] = "awaiting_answer"
        self._write_state(
            record, expected_version=record.version, target=record.status, state=state
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_QUESTION_GENERATED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={"question_id": question.question_id, "source": question.source},
        )
        return self._view(record)

    def submit_answer(
        self, session_id: uuid.UUID, answer: IntakeAnswer, *, current_user: User
    ) -> IntakeStateView:
        record = self._get_scoped_session(session_id, current_user=current_user)
        self._require_operation_allowed(record, PatientIntakeSessionStatus.QUESTIONING)
        state = dict(record.state)
        answers = list(state.get("answers") or [])

        if any(item.get("question_id") == answer.question_id for item in answers):
            # Already recorded (duplicate submission). First write wins; the
            # client gets the current state rather than a spurious conflict.
            return self._view(record)

        current = state.get("current_question") or {}
        if not current or current.get("question_id") != answer.question_id:
            raise InvalidIntakeStateError(
                "The submitted answer does not match the current question."
            )

        field = str(current.get("targets_field"))
        extracted = self._interpreter.interpret(field=field, answer_text=answer.answer_text)
        known = dict(state.get("known_information") or {})
        for key, value in self._authoritative_only(extracted).items():
            known[key] = value
        state["known_information"] = known
        state["answers"] = [
            *answers,
            {"question_id": answer.question_id, "answer_text": answer.answer_text},
        ]
        state["current_question"] = None
        self._write_state(
            record, expected_version=record.version, target=record.status, state=state
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_ANSWER_RECORDED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={"question_id": answer.question_id, "field": field},
        )
        return self._view(record)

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

        record = self._get_scoped_session(session_id, current_user=current_user)
        self._require_operation_allowed(record, PatientIntakeSessionStatus.QUESTIONING)
        state = dict(record.state)
        skipped = list(state.get("skipped_questions") or [])

        if any(item.get("question_id") == decline.question_id for item in skipped):
            return self._view(record)

        current = state.get("current_question") or {}
        if not current or current.get("question_id") != decline.question_id:
            raise InvalidIntakeStateError(
                "The declined question does not match the current question."
            )

        skipped.append(
            {
                "question_id": decline.question_id,
                "targets_field": current.get("targets_field"),
                "reason": decline.reason,
            }
        )
        state["skipped_questions"] = skipped
        state["current_question"] = None
        self._write_state(
            record, expected_version=record.version, target=record.status, state=state
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_ANSWER_RECORDED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={
                "question_id": decline.question_id,
                "field": str(current.get("targets_field")),
                "declined": decline.reason,
            },
        )
        return self._view(record)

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
            return self._view(record)
        self._require_operation_allowed(record, PatientIntakeSessionStatus.READY_FOR_REVIEW)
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
        self._write_state(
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
        return self._view(record)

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
        self._require_operation_allowed(record, PatientIntakeSessionStatus.COMPLETED)
        if record.patient_id is None:
            raise DemographicsRequiredError(
                "An intake cannot transfer without required demographics."
            )

        encounter = self._encounters.get_scoped_encounter(
            encounter_id, current_user=current_user
        )
        if encounter.patient_id != record.patient_id:
            raise PermissionDeniedError(
                "Refusing to transfer interview data onto a different patient's encounter."
            )
        if encounter.status not in ACTIVE_ENCOUNTER_STATUSES:
            raise InvalidStateTransitionError(
                "Intake cannot be recorded for a completed or cancelled encounter."
            )

        state = dict(record.state)
        prior_id = state.get("transferred_intake_record_id")
        if record.encounter_id is not None and record.encounter_id != encounter_id:
            raise InvalidIntakeStateError(
                "This interview was already transferred to a different encounter."
            )
        if (
            record.encounter_id == encounter_id
            and isinstance(prior_id, str)
            and prior_id
        ):
            existing = self._intake_records.get_by_id(uuid.UUID(prior_id))
            if existing is not None and existing.encounter_id == encounter_id:
                return TransferIntakeToEncounterResponse(
                    session_id=record.id,
                    encounter_id=encounter_id,
                    intake_record_id=existing.id,
                    patient_id=record.patient_id,
                    replayed=True,
                    view=self._view(record),
                )

        others, total = self._intake_records.list_for_encounter(
            encounter_id, limit=1, offset=0
        )
        if total > 0:
            raise InvalidIntakeStateError(
                "The encounter already has an intake record; refusing a duplicate transfer."
            )

        structured = self._structured_fields_from_session(state)
        if not REQUIRED_INTAKE_FIELDS.issubset(
            {key for key, value in structured.items() if str(value).strip()}
        ):
            raise InvalidIntakeStateError(
                "The completed interview does not contain a chief complaint to transfer."
            )
        validation_status = _compute_validation_status(structured)
        intake = self._intake_records.create(
            encounter_id=encounter.id,
            structured_fields=structured,
            validation_status=validation_status,
            recorded_by_id=current_user.id,
        )
        state["transferred_intake_record_id"] = str(intake.id)
        state["transferred_encounter_id"] = str(encounter.id)
        expected_version = record.version
        updated = self._sessions.update(
            record,
            expected_version=expected_version,
            state=state,
            encounter_id=encounter.id,
        )
        if not updated:
            raise ConcurrentModificationError(
                "This intake session was modified by another request. Reload and try again."
            )
        record.version = expected_version + 1
        record.state = state
        record.encounter_id = encounter.id
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_RECORD_CREATED.value,
            entity_type="intake_record",
            entity_id=intake.id,
            metadata={
                "encounter_id": str(encounter.id),
                "validation_status": validation_status.value,
                "source": "interview_transfer",
                "intake_session_id": str(record.id),
            },
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_SESSION_TRANSFERRED_TO_ENCOUNTER.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={
                "encounter_id": str(encounter.id),
                "intake_record_id": str(intake.id),
                "patient_id": str(record.patient_id),
            },
        )
        return TransferIntakeToEncounterResponse(
            session_id=record.id,
            encounter_id=encounter.id,
            intake_record_id=intake.id,
            patient_id=record.patient_id,
            replayed=False,
            view=self._view(record),
        )

    @staticmethod
    def _structured_fields_from_session(state: dict) -> dict[str, object]:
        """Map interview known_information onto IntakeRecord structured_fields."""

        known = dict(state.get("known_information") or {})
        symptom = dict(known.get("symptom_intake") or {})
        fields: dict[str, object] = {}
        concern = symptom.get("chief_concern") or known.get("chief_concern")
        if isinstance(concern, str) and concern.strip():
            fields["chief_complaint"] = concern.strip()
        allergies = known.get("known_allergies")
        if isinstance(allergies, str) and allergies.strip():
            fields["allergies"] = allergies.strip()
        medications = known.get("current_medications")
        if isinstance(medications, str) and medications.strip():
            fields["current_medications"] = medications.strip()
        return fields

    def abandon(self, session_id: uuid.UUID, *, current_user: User) -> IntakeStateView:
        """Explicitly close an interview. Never an accidental side effect."""

        record = self._get_scoped_session(session_id, current_user=current_user)
        if record.status is PatientIntakeSessionStatus.ABANDONED:
            return self._view(record)
        state = dict(record.state)
        state["completion_status"] = "abandoned"
        self._write_state(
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
        return self._view(record)

    # -- reads -----------------------------------------------------------

    def get_state(self, session_id: uuid.UUID, *, current_user: User) -> IntakeStateView:
        return self._view(self._get_scoped_session(session_id, current_user=current_user))

    # -- internals -------------------------------------------------------

    @staticmethod
    def _authoritative_only(extracted: dict[str, object]) -> dict[str, object]:
        """Drop anything that is not an allowlisted plan field (P1-8).

        This is the enforcement point where application code takes ownership
        of workflow state: even a rogue ``AnswerInterpreter`` cannot write
        ``demographics``, ``status`` or any other key. Protected keys are kept
        out by the allowlist itself - the module-level invariant asserts they
        can never become plan fields.
        """

        dropped = [key for key in extracted if key not in PLAN_FIELDS]
        if dropped:
            logger.warning(
                "intake answer interpreter returned non-plan keys; dropped (keys=%s)",
                sorted(dropped),
            )
        return {key: value for key, value in extracted.items() if key in PLAN_FIELDS}

    def _select_question(self, state: dict) -> IntakeQuestion | None:
        known = dict(state.get("known_information") or {})
        asked = tuple(str(item.get("question_id")) for item in state.get("questions_asked") or [])
        skipped = tuple(
            str(item.get("question_id")) for item in state.get("skipped_questions") or []
        )
        return self._questions.select(known=known, asked=asked, skipped=skipped)

    def _write_state(
        self,
        record: PatientIntakeSession,
        *,
        expected_version: int,
        target: PatientIntakeSessionStatus,
        state: dict,
        patient_id: uuid.UUID | None = None,
    ) -> None:
        """Validate the transition and apply it under optimistic concurrency.

        Every state-changing operation goes through here, so the transition
        policy and the version guard are each enforced in exactly one place.
        """

        self._require_transition(record.status, target)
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

    def _get_scoped_session(
        self, session_id: uuid.UUID, *, current_user: User
    ) -> PatientIntakeSession:
        record = self._sessions.get_by_id(session_id)
        if record is None:
            raise IntakeSessionNotFoundError()
        if record.created_by_id != current_user.id and current_user.role is not UserRole.ADMIN:
            # Same 404 as "does not exist": never confirm that an unauthorized
            # id names a real session.
            raise IntakeSessionNotFoundError()
        return record

    @staticmethod
    def _require_transition(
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

    @staticmethod
    def _require_operation_allowed(
        record: PatientIntakeSession, *allowed: PatientIntakeSessionStatus
    ) -> None:
        """Operation **precondition** - not a transition check.

        Some *actions* only make sense in certain states (answering a question
        while demographics are still missing, for instance). This rejects those
        without touching the transition policy; state *changes* are decided
        exclusively by :meth:`_require_transition`.
        """

        if record.status not in allowed:
            raise InvalidIntakeStateError(
                f"Intake session is '{record.status.value}' and cannot perform this step."
            )

    @staticmethod
    def _demographic_snapshot(patient: Patient | None) -> dict[str, object]:
        """The demographic values on file before this step, as plain values."""

        if patient is None:
            return {}
        return {
            "first_name": patient.first_name,
            "last_name": patient.last_name,
            "date_of_birth": patient.date_of_birth.isoformat(),
            "sex": patient.sex,
            "phone_number": patient.phone_number,
            "email": patient.email,
            "address": patient.address,
        }

    @staticmethod
    def _demographic_changes(
        prior: dict[str, object], supplied: dict[str, object]
    ) -> dict[str, object]:
        """Distinguish known, missing, newly supplied and updated fields.

        Nothing is inferred: a field counts as newly supplied only when there
        was no previous value, and as updated only when a previous value
        actually differs.
        """

        newly_supplied: list[str] = []
        updated: dict[str, list[object]] = {}
        for field in _DEMOGRAPHIC_FIELDS:
            before = prior.get(field)
            after = supplied.get(field)
            if after is None or str(after).strip() == "":
                continue
            if before is None or str(before).strip() == "":
                newly_supplied.append(field)
            elif str(before) != str(after):
                updated[field] = [before, after]
        return {"newly_supplied": newly_supplied, "updated": updated}

    def _view(
        self, record: PatientIntakeSession, *, match: PatientMatchResult | None = None
    ) -> IntakeStateView:
        raw = record.state or {}
        known = dict(raw.get("known_information") or {})
        state = IntakeState(
            session_id=record.id,
            patient_id=record.patient_id,
            encounter_id=record.encounter_id,
            flow=raw.get("flow", "new_patient"),
            known_information=known,
            missing_information=self._planner.missing_required(known=known),
            questions_asked=tuple(
                IntakeQuestion(**item) for item in (raw.get("questions_asked") or [])
            ),
            answers=tuple(IntakeAnswer(**item) for item in (raw.get("answers") or ())),
            skipped_questions=tuple(
                IntakeDecline(**item) for item in (raw.get("skipped_questions") or ())
            ),
            current_question=(
                IntakeQuestion(**raw["current_question"]) if raw.get("current_question") else None
            ),
            completion_status=raw.get("completion_status", "in_progress"),
        )
        demographics_now = dict(known.get("demographics") or {})
        review_raw = raw.get("demographics_review") or {}
        review = DemographicsReview(
            known=demographics_now,
            missing=tuple(
                field
                for field in _REQUIRED_DEMOGRAPHIC_FIELDS
                if not str(demographics_now.get(field) or "").strip()
            ),
            newly_supplied=tuple(review_raw.get("newly_supplied") or ()),
            updated=review_raw.get("updated") or {},
        )
        return IntakeStateView(
            status=record.status.value,
            state=state,
            demographics_review=review,
            match=match,
        )

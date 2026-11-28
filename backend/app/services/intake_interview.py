"""Progressive questioning of an intake interview (Phase 11A, step 4).

The planner decides the next question, never the model. One question is
outstanding at a time; answers and declines are recorded against it, and
:mod:`app.services.intake_answer_recording` decides what an answer may write.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.core.exceptions import InvalidIntakeStateError
from app.models.enums import AuditAction, PatientIntakeSessionStatus
from app.models.user import User
from app.schemas.patient_intake import IntakeAnswer, IntakeDecline, IntakeQuestion, IntakeStateView
from app.services.audit_service import AuditService
from app.services.intake_answer_recording import record_interpreted_answer, recordable_answer
from app.services.intake_questioning import AnswerInterpreter, QuestionSelector
from app.services.intake_session_store import IntakeSessionStore
from app.services.intake_state_codec import IntakeStateCodec
from app.services.intake_transitions import require_operation_allowed

__all__ = ["IntakeInterview"]


class IntakeInterview:
    """Issue, answer and decline the questions of one intake interview."""

    def __init__(
        self,
        *,
        store: IntakeSessionStore,
        codec: IntakeStateCodec,
        questions: QuestionSelector,
        interpreter: AnswerInterpreter,
        audit: AuditService,
    ) -> None:
        self._store = store
        self._codec = codec
        self._questions = questions
        self._interpreter = interpreter
        self._audit = audit

    def next_question(self, session_id: uuid.UUID, *, current_user: User) -> IntakeStateView:
        """Return the question currently awaiting an answer, or issue the next one.

        Idempotent (P1-6): while a question is outstanding this returns it
        unchanged instead of advancing, so a network retry can never burn a
        question and skip to the next one.
        """

        record = self._store.get_scoped(session_id, current_user=current_user)
        require_operation_allowed(
            record,
            PatientIntakeSessionStatus.QUESTIONING,
            PatientIntakeSessionStatus.READY_FOR_REVIEW,
        )
        state = dict(record.state)
        if state.get("current_question"):
            return self._codec.view(record)

        question = self._select_question(state)
        if question is None:
            # The planner only returns None when every required field is
            # present, so this is a genuine completion of the interview.
            state["current_question"] = None
            state["completion_status"] = "ready_for_review"
            self._store.write(
                record,
                expected_version=record.version,
                target=PatientIntakeSessionStatus.READY_FOR_REVIEW,
                state=state,
            )
            return self._codec.view(record)

        state["current_question"] = question.model_dump(mode="json")
        state["questions_asked"] = [
            *state.get("questions_asked", []),
            question.model_dump(mode="json"),
        ]
        state["completion_status"] = "awaiting_answer"
        self._store.write(
            record, expected_version=record.version, target=record.status, state=state
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_QUESTION_GENERATED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={"question_id": question.question_id, "source": question.source},
        )
        return self._codec.view(record)

    def submit_answer(
        self, session_id: uuid.UUID, answer: IntakeAnswer, *, current_user: User
    ) -> IntakeStateView:
        record = self._store.get_scoped(session_id, current_user=current_user)
        require_operation_allowed(record, PatientIntakeSessionStatus.QUESTIONING)
        state = dict(record.state)
        answers = list(state.get("answers") or [])

        if any(item.get("question_id") == answer.question_id for item in answers):
            # Already recorded (duplicate submission). First write wins; the
            # client gets the current state rather than a spurious conflict.
            return self._codec.view(record)

        current = state.get("current_question") or {}
        if not current or current.get("question_id") != answer.question_id:
            raise InvalidIntakeStateError(
                "The submitted answer does not match the current question."
            )

        field = str(current.get("targets_field"))
        interpreted = recordable_answer(
            self._interpreter.interpret(field=field, answer_text=answer.answer_text),
            asked_field=field,
            answer_text=answer.answer_text,
        )
        record_interpreted_answer(state, interpreted)
        state["answers"] = [
            *answers,
            {"question_id": answer.question_id, "answer_text": answer.answer_text},
        ]
        state["current_question"] = None
        self._store.write(
            record, expected_version=record.version, target=record.status, state=state
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_ANSWER_RECORDED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={
                "question_id": answer.question_id,
                "field": field,
                "provenance": interpreted.provenance.value,
            },
        )
        return self._codec.view(record)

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

        record = self._store.get_scoped(session_id, current_user=current_user)
        require_operation_allowed(record, PatientIntakeSessionStatus.QUESTIONING)
        state = dict(record.state)
        skipped = list(state.get("skipped_questions") or [])

        if any(item.get("question_id") == decline.question_id for item in skipped):
            return self._codec.view(record)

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
        self._store.write(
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
        return self._codec.view(record)

    def _select_question(self, state: dict[str, Any]) -> IntakeQuestion | None:
        known = dict(state.get("known_information") or {})
        asked = tuple(str(item.get("question_id")) for item in state.get("questions_asked") or [])
        skipped = tuple(
            str(item.get("question_id")) for item in state.get("skipped_questions") or []
        )
        return self._questions.select(known=known, asked=asked, skipped=skipped)

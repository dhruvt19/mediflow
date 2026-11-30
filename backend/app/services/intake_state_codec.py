"""Interview state as stored on the session row and as served to clients.

The intake session keeps its interview as one JSON object (``state``). This
codec builds a new session's state and projects a stored one into the typed
:class:`IntakeStateView`, using the same question planner as the mutation
paths, so "what is missing" and "what comes next" can never disagree.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.models.patient import Patient
from app.models.patient_intake_session import PatientIntakeSession
from app.schemas.patient_intake import (
    DemographicsReview,
    IntakeAnswer,
    IntakeDecline,
    IntakePrefill,
    IntakeQuestion,
    IntakeState,
    IntakeStateView,
    PatientIdentity,
    PatientMatchResult,
)
from app.services.intake_questioning import QuestionPlanner

__all__ = ["IntakeStateCodec"]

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


class IntakeStateCodec:
    """Build, read and project the interview state of an intake session."""

    def __init__(self, planner: QuestionPlanner) -> None:
        self._planner = planner

    @staticmethod
    def new_state(
        *,
        flow: str,
        identity: PatientIdentity,
        reason_for_visit: str,
        known: dict[str, object],
    ) -> dict[str, object]:
        """The state of a newly opened interview."""

        return {
            "flow": flow,
            "identity": identity.model_dump(mode="json"),
            "reason_for_visit": reason_for_visit,
            "known_information": known,
            "questions_asked": [],
            "answers": [],
            "skipped_questions": [],
            "current_question": None,
            "completion_status": "in_progress",
        }

    @staticmethod
    def demographic_snapshot(patient: Patient | None) -> dict[str, object]:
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
    def demographic_changes(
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

    def view(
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
            field_provenance=dict(raw.get("field_provenance") or {}),
            field_generation=dict(raw.get("field_generation") or {}),
            unconfirmed_mentions=dict(raw.get("unconfirmed_mentions") or {}),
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
            prefill=self.prefill(raw),
        )

    @staticmethod
    def prefill(raw: Mapping[str, object]) -> IntakePrefill | None:
        """The identify-step details, offered to later steps (AUD-048)."""

        identity = raw.get("identity")
        identity = dict(identity) if isinstance(identity, Mapping) else {}
        reason = raw.get("reason_for_visit")
        if not identity and not reason:
            return None
        return IntakePrefill(
            first_name=identity.get("first_name"),
            last_name=identity.get("last_name"),
            date_of_birth=identity.get("date_of_birth"),
            phone_number=identity.get("phone_number"),
            email=identity.get("email"),
            reason_for_visit=str(reason) if reason else None,
        )

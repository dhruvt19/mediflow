"""The visit's interview reaches the pre-visit summary whoever ran it (27 Nov rehearsal).

An admin runs the intake; the assigned doctor generates the summary from the
visit page. The interview used to be readable only by its interviewer, so the
doctor's summary listed every answered field as "not asked".
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from app.api.v1.endpoints.pre_visit_summaries import _intake_context
from app.services.pre_visit_analysis import _value_key

PATIENT = uuid.uuid4()
ENCOUNTER = uuid.uuid4()


def _view():
    state = SimpleNamespace(
        known_information={"known_allergies": "No known allergies."},
        questions_asked=[SimpleNamespace(targets_field="known_allergies")],
        skipped_questions=[],
    )
    return SimpleNamespace(state=state)


class _Intake:
    def __init__(self, view):
        self.view = view
        self.calls: list[tuple[uuid.UUID, uuid.UUID]] = []

    def attached_state_for_encounter(self, encounter_id, *, patient_id):
        self.calls.append((encounter_id, patient_id))
        return self.view

    def get_state(self, session_id, *, current_user):  # pragma: no cover - must not be used
        raise AssertionError("the visit path must not depend on who ran the interview")


class _Summary:
    def __init__(self, allowed: bool):
        self.allowed = allowed

    def may_read_patient(self, patient_id, *, current_user):
        return self.allowed


def _payload():
    return SimpleNamespace(patient_id=PATIENT, encounter_id=ENCOUNTER, intake_session_id=None)


def test_doctor_with_patient_access_reads_the_visit_interview():
    intake = _Intake(_view())
    known, asked, declines = _intake_context(
        _payload(), intake, _Summary(allowed=True), SimpleNamespace(id=uuid.uuid4())
    )
    assert known == {"known_allergies": "No known allergies."}
    assert asked == ("known_allergies",)
    assert declines == ()
    assert intake.calls == [(ENCOUNTER, PATIENT)]


def test_user_without_patient_access_reads_nothing():
    intake = _Intake(_view())
    result = _intake_context(
        _payload(), intake, _Summary(allowed=False), SimpleNamespace(id=uuid.uuid4())
    )
    assert result == ({}, (), ())
    assert intake.calls == []


def test_visit_without_interview_gives_empty_context():
    result = _intake_context(
        _payload(), _Intake(None), _Summary(allowed=True), SimpleNamespace(id=uuid.uuid4())
    )
    assert result == ({}, (), ())


def test_recorded_value_matches_claim_despite_closing_punctuation():
    assert _value_key("No known allergies.") == _value_key("No known allergies")
    assert _value_key("  Penicillin   (rash) ") == _value_key("penicillin (rash)")
    assert _value_key("Insulin glargine") != _value_key("Insulin")

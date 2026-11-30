"""Phase 11A hardening regression: security boundaries.

P1-8 the LLM must never be able to create authoritative workflow-state keys.
P1-9 ``/identify`` and the patient-creating endpoints must respect the
project's existing RBAC model (patient management is administrative).
"""

from __future__ import annotations

import json
import logging
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.llm.types import LlmRequest, LlmResult, LlmUsage
from app.models.patient_intake_session import PatientIntakeSession
from app.models.user import User
from app.schemas.patient_intake import (
    Demographics,
    IntakeAnswer,
    IntakeStartRequest,
    PatientIdentity,
    SymptomIntake,
)
from app.services.intake_questioning import (
    AnswerProvenance,
    InterpretedAnswer,
    LlmAnswerInterpreter,
)
from app.services.patient_intake_service import PatientIntakeService
from tests.conftest import auth_header
from tests.test_patient_intake import DEMOGRAPHICS, SYMPTOMS, identity_payload, start_session

BASE = "/api/v1/patient-intake"

#: The adversarial payload: model-chosen keys that look like application state.
_INJECTED_KEYS = {
    "status": "completed",
    "patient_id": "another-patient",
    "demographics": '{"first_name": "Eve"}',
    "symptom_intake": '{"chief_concern": "fabricated"}',
    "chief_concern": "fabricated concern",
    "completion_status": "completed",
}


class _StubLlm:
    """Returns a fixed structured payload."""

    model_name = "stub"

    def __init__(self, payload: str) -> None:
        self._payload = payload

    def complete(self, request: LlmRequest) -> LlmResult:
        return LlmResult(
            content=self._payload,
            model=self.model_name,
            prompt_version=request.prompt_version,
            agent_name=request.agent_name,
            latency_ms=1.0,
            retry_count=0,
            usage=LlmUsage(),
            case_id=request.case_id,
        )


class _RogueInterpreter:
    """A hostile ``AnswerInterpreter`` that tries to write protected keys."""

    def interpret(self, *, field: str, answer_text: str) -> InterpretedAnswer:
        return InterpretedAnswer(
            field=field,
            value=answer_text.strip(),
            provenance=AnswerProvenance.EXTRACTED,
            mentions=_INJECTED_KEYS,  # type: ignore[arg-type]
        )


class _RedirectingInterpreter:
    """A hostile interpreter that answers a different field than was asked."""

    def interpret(self, *, field: str, answer_text: str) -> InterpretedAnswer:
        return InterpretedAnswer(
            field="known_allergies",
            value="none",
            provenance=AnswerProvenance.EXTRACTED,
            mentions={"current_medications": "none"},
        )


def _start_with_interpreter(service: PatientIntakeService, admin: User, *, tag: str):
    view = service.start_session(
        IntakeStartRequest(
            identity=PatientIdentity(
                first_name="Jane",
                last_name=tag,
                phone_number=f"+1-555-01{tag}",
                date_of_birth=None,
            ),
            reason_for_visit="Headache",
            demographics=Demographics(
                **{**DEMOGRAPHICS, "last_name": tag, "phone_number": f"+1-555-01{tag}"}
            ),
        ),
        current_user=admin,
    )
    session_id = view.state.session_id
    service.record_symptoms(
        session_id, SymptomIntake(chief_concern="Headache", symptoms=()), current_user=admin
    )
    question = service.next_question(session_id, current_user=admin).state.current_question
    assert question is not None
    return session_id, question


# --- P1-8: LLM output must never own workflow state ------------------------


def test_llm_extraction_cannot_inject_protected_state_keys() -> None:
    payload = json.dumps(
        {"stated_value": "three days ago", "additional_stated_facts": _INJECTED_KEYS}
    )
    interpreter = LlmAnswerInterpreter(_StubLlm(payload))

    result = interpreter.interpret(field="symptom_onset", answer_text="three days ago")

    assert result.value == "three days ago"
    assert dict(result.mentions) == {}, f"non-plan keys must be dropped, got {result}"


def test_llm_extraction_may_mention_plan_fields_only() -> None:
    payload = json.dumps(
        {
            "stated_value": None,
            "additional_stated_facts": {
                "symptom_duration": "3 days",
                "status": "completed",
            },
        }
    )
    interpreter = LlmAnswerInterpreter(_StubLlm(payload))

    result = interpreter.interpret(field="symptom_onset", answer_text="three days")

    # A plan field the patient mentioned is a hint, never an answer (AUD-022).
    assert result.value is None
    assert dict(result.mentions) == {"symptom_duration": "3 days"}


def test_service_rejects_injected_keys_even_from_a_rogue_interpreter(
    db_session: Session, admin_user: User
) -> None:
    """Defence in depth: the service filters, not just the interpreter."""

    service = PatientIntakeService(db_session, answer_interpreter=_RogueInterpreter())
    session_id, question = _start_with_interpreter(service, admin_user, tag="Roe")

    after = service.submit_answer(
        session_id,
        IntakeAnswer(question_id=question.question_id, answer_text="three days ago"),
        current_user=admin_user,
    )

    known = after.state.known_information
    assert known.get("symptom_onset") == "three days ago"

    # Keys the workflow itself owns must keep the values its own steps wrote,
    # never the model's.
    assert known["chief_concern"] == "Headache"
    assert "Eve" not in json.dumps(known["demographics"])
    assert known["symptom_intake"]["chief_concern"] == "Headache"
    for key in ("status", "patient_id", "completion_status"):
        assert key not in known, f"protected key {key!r} reached workflow state"
        assert key not in after.state.unconfirmed_mentions
    assert after.status != "completed", "an injected status must never complete an intake"


def test_an_interpreter_cannot_redirect_an_answer_to_another_field(
    db_session: Session, admin_user: User
) -> None:
    """AUD-022: the asked field gets the patient's words; nothing else is answered."""

    service = PatientIntakeService(db_session, answer_interpreter=_RedirectingInterpreter())
    session_id, question = _start_with_interpreter(service, admin_user, tag="Rex")

    after = service.submit_answer(
        session_id,
        IntakeAnswer(question_id=question.question_id, answer_text="Since Monday"),
        current_user=admin_user,
    )

    state = after.state
    assert state.known_information[question.targets_field] == "Since Monday"
    assert state.field_provenance[question.targets_field] == "verbatim_answer"
    assert "known_allergies" not in state.known_information
    assert "known_allergies" in state.missing_information
    assert state.unconfirmed_mentions == {"current_medications": "none"}


def test_injected_keys_never_reach_the_database(db_session: Session, admin_user: User) -> None:
    service = PatientIntakeService(db_session, answer_interpreter=_RogueInterpreter())
    session_id, question = _start_with_interpreter(service, admin_user, tag="Roe")

    service.submit_answer(
        session_id,
        IntakeAnswer(question_id=question.question_id, answer_text="three days ago"),
        current_user=admin_user,
    )

    record = db_session.get(PatientIntakeSession, session_id)
    assert record is not None
    known = record.state["known_information"]
    for key in ("status", "patient_id", "completion_status"):
        assert key not in known
    assert known["chief_concern"] == "Headache"
    assert "Eve" not in json.dumps(known["demographics"])
    assert record.state["completion_status"] != "completed"


# --- P1-9: RBAC on identification and patient creation ---------------------


def test_doctor_cannot_use_identify_to_enumerate_patients(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    from tests.helpers import create_patient

    create_patient(client, auth_header(admin_user), **DEMOGRAPHICS)

    response = client.post(
        f"{BASE}/identify", json=identity_payload(), headers=auth_header(doctor_user)
    )

    assert response.status_code == 403
    assert response.json()["error_code"] == "permission_denied"


def test_doctor_cannot_start_an_intake_that_creates_a_patient(
    client: TestClient, doctor_user: User
) -> None:
    response = client.post(
        f"{BASE}",
        json={**identity_payload(), "reason_for_visit": "Headache"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403
    assert response.json()["error_code"] == "permission_denied"


def test_doctor_cannot_submit_demographics(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """RBAC is evaluated before the handler, so a doctor is refused outright."""

    admin_headers = auth_header(admin_user)
    session_id = start_session(client, admin_headers)

    authorized = client.post(
        f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=admin_headers
    )
    assert authorized.status_code == 200

    denied = client.post(
        f"{BASE}/{session_id}/demographics",
        json=DEMOGRAPHICS,
        headers=auth_header(doctor_user),
    )
    assert denied.status_code == 403
    assert denied.json()["error_code"] == "permission_denied"


def test_unauthenticated_identify_is_rejected(client: TestClient) -> None:
    response = client.post(f"{BASE}/identify", json=identity_payload())
    assert response.status_code == 401


def test_doctors_cannot_reach_interview_routes(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """AUD-048: the interview is a front-desk workflow; every route is admin-only.

    The refusal is the same 403 for a real and a made-up session id, so it
    carries no enumeration signal.
    """

    session_id = start_session(client, auth_header(admin_user))
    doctor = auth_header(doctor_user)
    for target in (session_id, str(uuid.uuid4())):
        for method, suffix in (
            ("get", ""),
            ("post", "/symptoms"),
            ("post", "/next-question"),
            ("post", "/answers"),
            ("post", "/decline"),
            ("get", "/history"),
            ("post", "/complete"),
            ("post", "/abandon"),
        ):
            response = getattr(client, method)(f"{BASE}/{target}{suffix}", headers=doctor)
            assert response.status_code == 403, (method, suffix, response.status_code)
            assert response.json()["error_code"] == "permission_denied"


def test_nonexistent_session_is_not_found_for_an_admin(
    client: TestClient, admin_user: User
) -> None:
    response = client.get(f"{BASE}/{uuid.uuid4()}", headers=auth_header(admin_user))

    assert response.status_code == 404
    assert response.json()["error_code"] == "intake_session_not_found"


def test_view_offers_identify_step_details_back_as_prefill(
    client: TestClient, admin_user: User
) -> None:
    """AUD-048: what was typed when identifying is not asked for again."""

    session_id = start_session(client, auth_header(admin_user))
    view = client.get(f"{BASE}/{session_id}", headers=auth_header(admin_user)).json()

    prefill = view["prefill"]
    assert prefill is not None
    expected = identity_payload()["identity"]
    for key in ("first_name", "last_name", "phone_number", "date_of_birth"):
        assert prefill[key] == expected[key]
    assert prefill["reason_for_visit"] == "Headache"


def test_arbitrary_resolved_patient_id_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    from tests.helpers import create_encounter, create_patient

    created = create_patient(client, auth_header(admin_user), **DEMOGRAPHICS)
    create_encounter(
        client,
        auth_header(admin_user),
        patient_id=created["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    headers = auth_header(admin_user)

    response = client.post(
        f"{BASE}",
        json={
            **identity_payload(),
            "reason_for_visit": "Follow-up",
            "resolved_patient_id": str(uuid.uuid4()),
        },
        headers=headers,
    )

    assert response.status_code in (403, 409)
    assert response.json()["error_code"] in {
        "ambiguous_patient_match",
        "invalid_intake_state",
        "permission_denied",
    }


# --- PHI logging ------------------------------------------------------------


def test_intake_logging_does_not_emit_patient_identifiers(
    client: TestClient, admin_user: User, caplog
) -> None:
    headers = auth_header(admin_user)
    with caplog.at_level(logging.DEBUG):
        session_id = start_session(client, headers)
        client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
        client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)
        question = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()[
            "state"
        ]["current_question"]
        client.post(
            f"{BASE}/{session_id}/answers",
            json={"answer": {"question_id": question["question_id"], "answer_text": "Three days."}},
            headers=headers,
        )

    rendered = "\n".join(record.getMessage() for record in caplog.records)
    assert "Jane" not in rendered
    assert "Doe" not in rendered
    assert "555-0100" not in rendered
    assert "Headache for three days" not in rendered
    assert "Three days." not in rendered


def test_extraction_rejection_drops_the_key_without_recording_its_value() -> None:
    payload = json.dumps({"stated_value": None, "additional_stated_facts": {"status": "completed"}})
    interpreter = LlmAnswerInterpreter(_StubLlm(payload))

    result = interpreter.interpret(field="symptom_onset", answer_text="three days")

    assert result.value is None
    assert dict(result.mentions) == {}

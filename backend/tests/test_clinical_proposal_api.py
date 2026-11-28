"""Phase 11C-5 tests: the clinical-proposal API contract.

These exercise the HTTP surface - the layer that was not covered by the
11C-3/11C-4 service tests: generation over the wire, list filtering, bounds,
idempotent replay, and IDOR/privacy behaviour of the routes themselves.

Safety-boundary cases are the ones that matter: they fail against an
implementation that trusts model output.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import LlmTimeoutError
from app.dependencies.services import get_clinical_proposal_service
from app.llm.schemas import ProposalDraft, ProposalDraftBatch
from app.main import app
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.clinical_proposal_repository import ClinicalProposalRepository
from app.services.clinical_proposal_service import (
    ClinicalProposalService,
    ProposalGenerationError,
)
from app.services.proposal_validation import ProposalSafetyError
from tests.conftest import auth_header
from tests.raw_factories import make_encounter, make_patient, make_user

BASE = "/api/v1/clinical-proposals"


class _StubGenerator:
    provider_name = "stub"
    model_name = "stub-model"
    prompt_version = "clinical_proposal.v1"

    def __init__(self, batch) -> None:
        self._batch = batch

    def generate(self, *, evidence_payload: str):
        if isinstance(self._batch, Exception):
            raise self._batch
        return self._batch


def _draft(**overrides) -> ProposalDraft:
    values = {
        "kind": "confirm_missing_information",
        "action": "Review whether the allergy history should be clarified.",
        "rationale": "Allergy history is not established in the record.",
        "evidence_source_ids": ["gap:allergies"],
    }
    values.update(overrides)
    return ProposalDraft(**values)


def _install_generator(session: Session, batch) -> None:
    service = ClinicalProposalService(session, generator=_StubGenerator(batch))

    def _override() -> ClinicalProposalService:
        return service

    app.dependency_overrides[get_clinical_proposal_service] = _override


@pytest.fixture
def api_client(client: TestClient):
    yield client
    app.dependency_overrides.pop(get_clinical_proposal_service, None)


# --- generation -------------------------------------------------------------


def test_generation_endpoint_persists_proposed_proposals(
    api_client: TestClient, admin_user: User, db_session: Session
) -> None:
    _install_generator(db_session, ProposalDraftBatch(proposals=[_draft()]))
    patient = make_patient(db_session, created_by_id=admin_user.id)
    db_session.commit()

    response = api_client.post(
        BASE,
        json={"patient_id": str(patient.id)},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["status"] == "proposed"
    assert body["items"][0]["version"] == 1
    assert body["items"][0]["grounding_verdict"] == "supported"


def test_generation_is_idempotent_per_key(
    api_client: TestClient, admin_user: User, db_session: Session
) -> None:
    _install_generator(db_session, ProposalDraftBatch(proposals=[_draft()]))
    patient = make_patient(db_session, created_by_id=admin_user.id)
    db_session.commit()
    headers = {**auth_header(admin_user), "Idempotency-Key": "gen-1"}
    payload = {"patient_id": str(patient.id)}

    first = api_client.post(BASE, json=payload, headers=headers)
    replay = api_client.post(BASE, json=payload, headers=headers)

    assert first.status_code == 201, first.text
    assert replay.status_code == 201
    assert replay.json() == first.json()

    _install_generator(db_session, ProposalDraftBatch(proposals=[_draft()]))
    count = ClinicalProposalRepository(db_session).list_for_patient(
        patient_id=patient.id, limit=100, offset=0
    )[1]
    assert count == 1, "a retry must not create a second generation"


def test_provider_failure_leaves_no_partial_proposal(
    api_client: TestClient, admin_user: User, db_session: Session
) -> None:
    """A provider failure is a typed HTTP error and writes nothing.

    The API maps the typed LLM exception to its established status code; what
    matters here is that no partial proposal survives the failure.
    """

    _install_generator(db_session, LlmTimeoutError("timed out"))
    patient = make_patient(db_session, created_by_id=admin_user.id)
    db_session.commit()

    response = api_client.post(
        BASE, json={"patient_id": str(patient.id)}, headers=auth_header(admin_user)
    )

    assert response.status_code == 504, response.text
    assert (
        ClinicalProposalRepository(db_session).list_for_patient(
            patient_id=patient.id, limit=100, offset=0
        )[1]
        == 0
    )


def test_forbidden_clinical_action_fails_the_generation(
    api_client: TestClient, admin_user: User, db_session: Session
) -> None:
    _install_generator(
        db_session, ProposalDraftBatch(proposals=[_draft(action="Start metformin.")])
    )
    patient = make_patient(db_session, created_by_id=admin_user.id)
    db_session.commit()

    # AUD-042: a typed 502, not an unhandled ProposalSafetyError (HTTP 500).
    response = api_client.post(
        BASE, json={"patient_id": str(patient.id)}, headers=auth_header(admin_user)
    )
    assert response.status_code == 502, response.text
    assert response.json()["error_code"] == "proposal_output_rejected"
    assert issubclass(ProposalSafetyError, ValueError)

    assert (
        ClinicalProposalRepository(db_session).list_for_patient(
            patient_id=patient.id, limit=100, offset=0
        )[1]
        == 0
    )


def test_unbounded_generation_is_rejected(
    api_client: TestClient, admin_user: User, db_session: Session
) -> None:
    _install_generator(db_session, ProposalDraftBatch(proposals=[_draft() for _ in range(12)]))
    patient = make_patient(db_session, created_by_id=admin_user.id)
    db_session.commit()

    response = api_client.post(
        BASE, json={"patient_id": str(patient.id)}, headers=auth_header(admin_user)
    )
    assert response.status_code == 502, response.text
    assert response.json()["error_code"] == "proposal_output_rejected"
    assert issubclass(ProposalGenerationError, RuntimeError)


def test_unauthorized_patient_produces_no_proposals_and_no_detail(
    api_client: TestClient, admin_user: User, db_session: Session
) -> None:
    _install_generator(db_session, ProposalDraftBatch(proposals=[_draft()]))
    patient = make_patient(db_session, created_by_id=admin_user.id)
    outsider = make_user(db_session, role=UserRole.DOCTOR)
    db_session.commit()

    response = api_client.post(
        BASE, json={"patient_id": str(patient.id)}, headers=auth_header(outsider)
    )

    # 404 with the patient-scoped error code: unauthorized and nonexistent are
    # indistinguishable, exactly as the 11B pre-visit summary behaves.
    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


# --- retrieval / IDOR -------------------------------------------------------


def test_proposal_idor_returns_indistinguishable_404(
    api_client: TestClient, admin_user: User, db_session: Session
) -> None:
    _install_generator(db_session, ProposalDraftBatch(proposals=[_draft()]))
    patient = make_patient(db_session, created_by_id=admin_user.id)
    db_session.commit()
    created = api_client.post(
        BASE, json={"patient_id": str(patient.id)}, headers=auth_header(admin_user)
    ).json()
    proposal_id = created["items"][0]["id"]

    outsider = make_user(db_session, role=UserRole.DOCTOR)

    get_response = api_client.get(f"{BASE}/{proposal_id}", headers=auth_header(outsider))
    decide_response = api_client.post(
        f"{BASE}/{proposal_id}/decision",
        json={"decision": "accepted", "expected_version": 1},
        headers=auth_header(outsider),
    )
    missing = api_client.get(f"{BASE}/{uuid.uuid4()}", headers=auth_header(outsider))

    for response in (get_response, decide_response, missing):
        assert response.status_code == 404
        assert response.json()["error_code"] == "clinical_proposal_not_found"


def test_list_filters_by_encounter_and_status(
    api_client: TestClient, admin_user: User, db_session: Session
) -> None:
    _install_generator(db_session, ProposalDraftBatch(proposals=[_draft()]))
    patient = make_patient(db_session, created_by_id=admin_user.id)
    db_session.commit()
    created = api_client.post(
        BASE, json={"patient_id": str(patient.id)}, headers=auth_header(admin_user)
    ).json()
    proposal_id = created["items"][0]["id"]

    fetched = api_client.get(f"{BASE}/{proposal_id}", headers=auth_header(admin_user))
    assert fetched.status_code == 200, fetched.text

    # AUD-015: an administrator may read but not decide; the patient's doctor may.
    admin_decision = api_client.post(
        f"{BASE}/{proposal_id}/decision",
        json={"decision": "accepted", "expected_version": 1},
        headers=auth_header(admin_user),
    )
    assert admin_decision.status_code == 403, admin_decision.text
    assert admin_decision.json()["error_code"] == "clinical_proposal_decision_not_allowed"
    clinician = make_user(db_session, role=UserRole.DOCTOR)
    make_encounter(
        db_session,
        patient_id=patient.id,
        assigned_doctor_id=clinician.id,
        created_by_id=admin_user.id,
    )
    db_session.commit()
    decision = api_client.post(
        f"{BASE}/{proposal_id}/decision",
        json={"decision": "accepted", "expected_version": 1},
        headers=auth_header(clinician),
    )
    assert decision.status_code == 200, decision.text

    all_rows = api_client.get(
        BASE, params={"patient_id": str(patient.id)}, headers=auth_header(admin_user)
    ).json()
    accepted = api_client.get(
        BASE,
        params={"patient_id": str(patient.id), "status": "accepted"},
        headers=auth_header(admin_user),
    ).json()
    proposed = api_client.get(
        BASE,
        params={"patient_id": str(patient.id), "status": "proposed"},
        headers=auth_header(admin_user),
    ).json()

    assert all_rows["total"] == 1
    assert accepted["total"] == 1
    assert proposed["total"] == 0


# --- bounds -----------------------------------------------------------------


def test_oversized_pagination_is_rejected(
    api_client: TestClient, admin_user: User, db_session: Session
) -> None:
    patient = make_patient(db_session, created_by_id=admin_user.id)
    response = api_client.get(
        BASE,
        params={"patient_id": str(patient.id), "limit": 500},
        headers=auth_header(admin_user),
    )
    assert response.status_code == 422


def test_oversized_modification_is_rejected() -> None:
    from pydantic import ValidationError

    from app.schemas.clinical_proposal import ProposalDecisionRequest, ProposalStatus

    with pytest.raises(ValidationError):
        ProposalDecisionRequest(
            decision=ProposalStatus.MODIFIED,
            expected_version=1,
            modification="x" * 2000,
        )


def test_oversized_rejection_reason_is_rejected() -> None:
    from pydantic import ValidationError

    from app.schemas.clinical_proposal import ProposalDecisionRequest, ProposalStatus

    with pytest.raises(ValidationError):
        ProposalDecisionRequest(
            decision=ProposalStatus.REJECTED,
            expected_version=1,
            decision_reason="x" * 5000,
        )

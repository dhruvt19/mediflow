"""Guarded PostgreSQL idempotency combined with real provider admission.

Run only via phase12_e2e.run --isolated-acceptance --suite regression.
The synthetic HTTP transport is the only provider seam.
"""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx
import pytest
from fastapi import Depends, FastAPI, Header
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.idempotency_helper import run_idempotent
from app.core.config import get_settings
from app.core.exception_handlers import register_exception_handlers
from app.core.traffic import (
    ProviderInputTooLarge,
    TrafficControls,
    TrafficRejected,
    TrafficUnavailable,
    provider_actor,
)
from app.core.traffic_middleware import TrafficLimitMiddleware
from app.dependencies.db import get_db
from app.dependencies.rbac import require_admin
from app.llm.client import OpenAICompatibleLlmClient
from app.llm.types import LlmRequest
from app.models.audit_event import AuditEvent
from app.models.idempotency_key import IdempotencyKey
from app.models.patient import Patient
from app.models.user import User
from app.orchestration.runtime import GraphRuntime
from app.schemas.patient import PatientCreate
from app.services.idempotency_service import IdempotencyService
from app.services.patient_service import PatientService
from tests.committed_cleanup import (
    committed_state,  # noqa: F401  (pytest fixture, used by name)
    shared_admin,
)
from tests.conftest import auth_header, test_engine
from tests.test_orchestration_workflow import _ready_encounter


@pytest.mark.usefixtures("committed_state")
def test_traffic_postgres_replay_concurrent_duplicates_and_budget_rollback(tmp_path) -> None:
    # Each request gets its own connection and really commits, so the two
    # duplicates race on PostgreSQL's unique reservation. One shared connection
    # (``db_session``) cannot do that: both threads would run inside a single
    # transaction, the loser would see the winner's uncommitted placeholder and
    # its rollback would undo the winner's work.
    admin_user = shared_admin()
    s = get_settings().model_copy(
        update={
            "traffic_controls_enabled": True,
            "traffic_store_path": str(tmp_path / "control.sqlite"),
            "traffic_key_secret": "synthetic-private-quota-key-" * 3,
            "provider_global_calls_per_day": 1,
        }
    )
    controls = TrafficControls(s, initialize=True, clock=lambda: 100)
    calls = []
    started = threading.Event()

    def handler(_: httpx.Request) -> httpx.Response:
        calls.append(provider_actor.get())
        started.set()
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    provider = OpenAICompatibleLlmClient(
        base_url="https://fake.invalid",
        api_key="synthetic",
        model="fake",
        timeout_seconds=1,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        controls=controls,
    )
    factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    app = FastAPI()
    register_exception_handlers(app)
    app.add_middleware(TrafficLimitMiddleware, controls=controls)

    def database():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = database
    suffix = uuid.uuid4().hex
    endpoint = "/api/v1/mf05-probe-" + suffix

    @app.post(endpoint)
    def probe(
        key: str = Header(alias="Idempotency-Key"),
        user: User = Depends(require_admin),
        session: Session = Depends(get_db),
    ):
        def operation():
            provider.complete(
                LlmRequest(
                    agent_name="probe",
                    prompt_version="probe",
                    system_prompt="synthetic",
                    user_prompt="synthetic",
                )
            )
            patient = PatientService(session).create_patient(
                PatientCreate(
                    first_name="MF05",
                    last_name=suffix,
                    date_of_birth=date(1990, 1, 1),
                    sex="unspecified",
                    phone_number="+1-555-0100",
                ),
                current_user=user,
            )
            return 201, {"id": str(patient.id)}

        return run_idempotent(
            IdempotencyService(session),
            idempotency_key=key,
            endpoint=endpoint,
            payload={"synthetic_case": suffix},
            operation=operation,
            authorize=lambda: require_admin(user),
        )

    key = uuid.uuid4().hex
    headers = {**auth_header(admin_user), "Idempotency-Key": key}
    with TestClient(app) as http:
        # Two real request sessions race on PostgreSQL's unique reservation.
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: http.post(endpoint, headers=headers), range(2)))
        assert all(response.status_code == 201 for response in responses)
        assert responses[0].json() == responses[1].json()
        assert calls == ["user:" + str(admin_user.id)]
        assert started.is_set()
        assert http.post(endpoint, headers=headers).json() == responses[0].json()
        models = (Patient, AuditEvent, IdempotencyKey)
        with factory() as check:
            before = [check.scalar(select(func.count()).select_from(model)) for model in models]
        denied = http.post(endpoint, headers={**headers, "Idempotency-Key": uuid.uuid4().hex})
        assert denied.status_code == 429
        assert int(denied.headers["Retry-After"]) > 0
        with factory() as check:
            after = [check.scalar(select(func.count()).select_from(model)) for model in models]
        assert after == before  # Includes no leaked idempotency placeholder/audit.
        assert len(calls) == 1
    provider._http.close()


@pytest.mark.parametrize("error", [TrafficRejected, TrafficUnavailable, ProviderInputTooLarge])
def test_traffic_workflow_admission_error_preserves_http_contract(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    monkeypatch,
    error,
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)

    def rejected(*args, **kwargs):
        raise error()

    monkeypatch.setattr(GraphRuntime, "start", rejected)
    response = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers={**auth_header(doctor_user), "Idempotency-Key": uuid.uuid4().hex},
    )
    assert response.status_code == error.status_code
    assert response.json()["error_code"] == error.error_code
    if error is not ProviderInputTooLarge:
        assert int(response.headers["Retry-After"]) > 0


def test_traffic_regeneration_rejection_preserves_revision_and_attempt(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    monkeypatch,
) -> None:
    from tests.test_workflow_phase7 import _list_revisions, _regenerate, _start

    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    workflow_id = started["workflow_id"]
    before = _list_revisions(client, doctor_user, workflow_id)

    def rejected(*args, **kwargs):
        raise TrafficRejected(17)

    monkeypatch.setattr(GraphRuntime, "regenerate_documentation", rejected)
    response = _regenerate(client, doctor_user, workflow_id, idempotency_key=uuid.uuid4().hex)
    assert response.status_code == 429, response.text
    assert response.headers["Retry-After"] == "17"
    assert _list_revisions(client, doctor_user, workflow_id) == before
    workflow = client.get(f"/api/v1/workflows/{workflow_id}", headers=auth_header(doctor_user))
    assert workflow.json()["regeneration_attempt"] == 0


def test_traffic_provider_denial_rolls_back_real_graph_checkpoints(
    client: TestClient,
    db_session: Session,
    admin_user: User,
    doctor_user: User,
    _shared_graph_runtime,
    monkeypatch,
    tmp_path,
) -> None:
    from app.orchestration.identifiers import compute_workflow_id

    encounter = _ready_encounter(client, admin_user, doctor_user)
    db_session.commit()
    s = get_settings().model_copy(
        update={
            "traffic_controls_enabled": True,
            "traffic_store_path": str(tmp_path / "checkpoint-controls.sqlite"),
            "traffic_key_secret": "synthetic-private-quota-key-" * 3,
            "provider_global_calls_per_day": 1,
        }
    )
    controls = TrafficControls(s, initialize=True, clock=lambda: 100)
    controls.finish_provider(controls.reserve_provider("operator"), terminal=True)
    calls = []
    provider = OpenAICompatibleLlmClient(
        base_url="https://fake.invalid",
        api_key="synthetic",
        model="fake",
        timeout_seconds=1,
        http_client=httpx.Client(transport=httpx.MockTransport(lambda r: calls.append(r))),
        controls=controls,
    )

    def denied_generation(state):
        return provider.complete(
            LlmRequest(
                agent_name="probe",
                prompt_version="probe",
                system_prompt="synthetic",
                user_prompt="synthetic",
            )
        )

    monkeypatch.setattr(_shared_graph_runtime._documentation_service, "generate", denied_generation)
    factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)

    def database():
        with factory() as session:
            yield session  # Production get_db closes/rolls back failed request sessions.

    previous = client.app.dependency_overrides[get_db]
    client.app.dependency_overrides[get_db] = database
    models = (AuditEvent, IdempotencyKey)
    with factory() as check:
        before = [check.scalar(select(func.count()).select_from(model)) for model in models]
    try:
        response = client.post(
            "/api/v1/workflows",
            json={"encounter_id": encounter["id"]},
            headers={**auth_header(doctor_user), "Idempotency-Key": uuid.uuid4().hex},
        )
        assert response.status_code == 429, response.text
        workflow_id = compute_workflow_id(uuid.UUID(encounter["id"]))
        assert not _shared_graph_runtime.get_state(workflow_id=workflow_id).values
        with factory() as check:
            after = [check.scalar(select(func.count()).select_from(model)) for model in models]
        assert after == before
        assert calls == []
    finally:
        client.app.dependency_overrides[get_db] = previous
        provider._http.close()

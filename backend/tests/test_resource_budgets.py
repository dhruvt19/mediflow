"""SEC-008: bounded admission before persistence, workflows or AI processing."""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.v1.endpoints import clinical_documents, intake_records, patient_intake
from app.core.exception_handlers import register_exception_handlers
from app.core.middleware import correlation_id_middleware
from app.core.payload_limits import ClinicalPayloadLimitMiddleware
from app.dependencies.rbac import require_admin, require_any_role, require_doctor
from app.dependencies.services import (
    get_clinical_document_service,
    get_idempotency_service,
    get_intake_service,
    get_patient_intake_service,
)
from app.schemas.clinical_document import ClinicalDocumentCreate, ClinicalDocumentUpdate
from app.schemas.intake_record import IntakeRecordCreate, IntakeRecordUpdate
from app.schemas.patient_intake import SymptomIntake, SymptomReport
from app.schemas.resource_budgets import (
    MAX_CLINICAL_BODY_BYTES,
    MAX_DOCUMENT_CHARS,
    MAX_INTAKE_DEPTH,
    MAX_INTAKE_ENTRIES,
    MAX_INTAKE_KEY_CHARS,
    MAX_INTAKE_LIST_ITEMS,
    MAX_INTAKE_OBJECT_KEYS,
    MAX_INTAKE_STRING_CHARS,
    MAX_INTAKE_TEXT_CHARS,
    validate_intake_fields,
)


@pytest.mark.parametrize("model", [ClinicalDocumentCreate, ClinicalDocumentUpdate])
def test_document_character_boundary(model: type) -> None:
    fields = {"document_type": "soap_note", "version": 1}
    assert len(model(content="x" * MAX_DOCUMENT_CHARS, **fields).content) == MAX_DOCUMENT_CHARS
    with pytest.raises(ValidationError):
        model(content="x" * (MAX_DOCUMENT_CHARS + 1), **fields)


def _versioned(model: type) -> dict[str, int]:
    """Updates name the version they were made against (AUD-050)."""

    return {"version": 1} if model is IntakeRecordUpdate else {}


@pytest.mark.parametrize("model", [IntakeRecordCreate, IntakeRecordUpdate])
def test_intake_text_boundary(model: type) -> None:
    count, rest = divmod(MAX_INTAKE_TEXT_CHARS, MAX_INTAKE_STRING_CHARS)
    fields = {str(i): "x" * MAX_INTAKE_STRING_CHARS for i in range(count)}
    if rest:
        fields["remainder"] = "x" * rest
    assert model(structured_fields=fields, **_versioned(model)).structured_fields == fields
    fields["extra"] = "x"
    with pytest.raises(ValidationError):
        model(structured_fields=fields, **_versioned(model))


@pytest.mark.parametrize("model", [IntakeRecordCreate, IntakeRecordUpdate])
def test_intake_scalar_boundary(model: type) -> None:
    model(structured_fields={"notes": "x" * MAX_INTAKE_STRING_CHARS}, **_versioned(model))
    with pytest.raises(ValidationError):
        model(structured_fields={"notes": "x" * (MAX_INTAKE_STRING_CHARS + 1)}, **_versioned(model))


def test_intake_collection_key_and_depth_boundaries() -> None:
    validate_intake_fields({"items": list(range(MAX_INTAKE_LIST_ITEMS))})
    validate_intake_fields({str(i): i for i in range(MAX_INTAKE_OBJECT_KEYS)})
    validate_intake_fields({"x" * MAX_INTAKE_KEY_CHARS: "value"})
    deep: object = "leaf"
    for _ in range(MAX_INTAKE_DEPTH):
        deep = [deep]
    validate_intake_fields(deep)
    for bad in (
        {"items": list(range(MAX_INTAKE_LIST_ITEMS + 1))},
        {str(i): i for i in range(MAX_INTAKE_OBJECT_KEYS + 1)},
        {"x" * (MAX_INTAKE_KEY_CHARS + 1): "value"},
        [deep],
    ):
        with pytest.raises(ValueError):
            validate_intake_fields(bad)


def test_total_entry_boundary_and_pathological_values() -> None:
    fields = {str(i): list(range(15)) for i in range(15)}
    fields["last"] = list(range(14))
    # Root + 15 containers + 225 scalars + one container + 14 scalars = 256.
    assert MAX_INTAKE_ENTRIES == 256
    validate_intake_fields(fields)
    fields["last"].append(1)
    with pytest.raises(ValueError):
        validate_intake_fields(fields)
    cycle = []
    cycle.append(cycle)
    for invalid in [cycle, {"v": float("nan")}, {"v": float("inf")}, {"v": object()}]:
        with pytest.raises(ValueError):
            validate_intake_fields(invalid)


def test_symptom_collections_and_nested_text_are_bounded() -> None:
    symptom = {"name": "synthetic", "patient_stated_concerns": []}
    SymptomIntake(chief_concern="synthetic", symptoms=[symptom] * MAX_INTAKE_LIST_ITEMS)
    for fields in [
        {"chief_concern": "synthetic", "symptoms": [symptom] * (MAX_INTAKE_LIST_ITEMS + 1)},
        {
            "chief_concern": "synthetic",
            "symptoms": [
                {**symptom, "patient_stated_concerns": ["x"] * (MAX_INTAKE_LIST_ITEMS + 1)}
            ],
        },
        {
            "chief_concern": "synthetic",
            "symptoms": [
                {**symptom, "patient_stated_concerns": ["x" * (MAX_INTAKE_STRING_CHARS + 1)]}
            ],
        },
    ]:
        with pytest.raises(ValidationError):
            SymptomIntake.model_validate(fields)


@pytest.fixture
def admission_client() -> tuple[TestClient, Mock]:
    app = FastAPI()
    register_exception_handlers(app)
    app.add_middleware(ClinicalPayloadLimitMiddleware)
    app.middleware("http")(correlation_id_middleware)
    for router in (
        clinical_documents.router,
        clinical_documents.document_router,
        intake_records.router,
        patient_intake.router,
    ):
        app.include_router(router, prefix="/api/v1")
    downstream = Mock()
    for dependency in (
        get_clinical_document_service,
        get_idempotency_service,
        get_intake_service,
        get_patient_intake_service,
    ):
        app.dependency_overrides[dependency] = lambda: downstream
    for dependency in (require_admin, require_any_role, require_doctor):
        app.dependency_overrides[dependency] = lambda: Mock()
    return TestClient(app, raise_server_exceptions=False), downstream


@pytest.mark.parametrize(
    "method,path,payload",
    [
        (
            "post",
            f"/api/v1/encounters/{uuid.uuid4()}/clinical-documents",
            {"document_type": "soap_note", "content": "x" * (MAX_DOCUMENT_CHARS + 1)},
        ),
        (
            "patch",
            f"/api/v1/clinical-documents/{uuid.uuid4()}",
            {"version": 1, "content": "x" * (MAX_DOCUMENT_CHARS + 1)},
        ),
        (
            "post",
            f"/api/v1/encounters/{uuid.uuid4()}/intake-records",
            {"structured_fields": {"notes": "x" * (MAX_INTAKE_STRING_CHARS + 1)}},
        ),
        (
            "patch",
            f"/api/v1/encounters/{uuid.uuid4()}/intake-records/{uuid.uuid4()}",
            {"structured_fields": {"notes": "x" * (MAX_INTAKE_STRING_CHARS + 1)}},
        ),
        (
            "post",
            f"/api/v1/patient-intake/{uuid.uuid4()}/symptoms",
            {
                "symptoms": {
                    "chief_concern": "synthetic",
                    "symptoms": [{"name": "synthetic"}] * (MAX_INTAKE_LIST_ITEMS + 1),
                }
            },
        ),
    ],
    ids=["document-create", "document-edit", "intake-create", "intake-edit", "symptoms"],
)
def test_schema_rejection_never_invokes_services(
    admission_client: tuple[TestClient, Mock], method: str, path: str, payload: dict
) -> None:
    client, downstream = admission_client
    response = getattr(client, method)(
        path, json=payload, headers={"X-Correlation-ID": "sec008-synthetic"}
    )
    assert response.status_code == 422
    assert response.json()["correlation_id"] == "sec008-synthetic"
    assert (
        not downstream.mock_calls
    ), "No persistence, workflow, audit, RAG or LLM service is invoked"


@pytest.mark.parametrize("headers", [{}, {"content-length": "1"}, {"transfer-encoding": "chunked"}])
def test_transport_boundary_counts_actual_stream_and_never_routes(headers: dict) -> None:
    for size, expected in [(MAX_CLINICAL_BODY_BYTES, 204), (MAX_CLINICAL_BODY_BYTES + 1, 413)]:
        called = Mock()
        sent = []
        chunks = iter(
            [
                {"type": "http.request", "body": b"x" * (size // 2), "more_body": True},
                {"type": "http.request", "body": b"x" * (size - size // 2), "more_body": False},
            ]
        )

        async def receive(chunks=chunks):
            return next(chunks)

        async def send(message, sent=sent):
            sent.append(message)

        async def downstream(scope, receive, send, called=called):
            message = await receive()
            called(len(message["body"]))
            await send({"type": "http.response.start", "status": 204, "headers": []})

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/patient-intake",
            "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
            "state": {"correlation_id": "sec008-stream"},
        }
        asyncio.run(ClinicalPayloadLimitMiddleware(downstream)(scope, receive, send))
        assert sent[0]["status"] == expected
        if expected == 204:
            called.assert_called_once_with(size)
        else:
            called.assert_not_called()
            assert json.loads(sent[1]["body"])["correlation_id"] == "sec008-stream"


def test_transport_cap_is_scoped_to_clinical_mutations() -> None:
    called = Mock()

    async def downstream(scope, receive, send):
        called()

    async def forbidden():
        raise AssertionError("Unrelated requests must not be buffered")

    async def send(message):
        pass

    for path, method in [
        ("/api/v1/patient-files/upload", "POST"),
        ("/api/v1/clinical-documents", "GET"),
    ]:
        asyncio.run(
            ClinicalPayloadLimitMiddleware(downstream)(
                {"type": "http", "path": path, "method": method}, forbidden, send
            )
        )
    assert called.call_count == 2


def test_existing_typed_symptoms_remain_supported() -> None:
    symptom = SymptomReport(name="synthetic", description="Synthetic reported concern")
    intake = SymptomIntake(chief_concern="Synthetic concern", symptoms=(symptom,))
    assert intake.symptoms == (symptom,)


def test_oversized_invalid_unicode_is_a_controlled_validation_response(
    admission_client: tuple[TestClient, Mock],
) -> None:
    client, downstream = admission_client
    payload = {"document_type": "soap_note", "content": "\ud800" * (MAX_DOCUMENT_CHARS + 1)}
    response = client.post(
        f"/api/v1/encounters/{uuid.uuid4()}/clinical-documents",
        content=json.dumps(payload).encode("ascii"),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert not downstream.mock_calls


@pytest.mark.parametrize("model", [ClinicalDocumentCreate, ClinicalDocumentUpdate])
def test_document_unicode_budget_preserves_valid_text_and_rejects_lone_surrogates(
    model: type,
) -> None:
    fields = {"document_type": "soap_note", "version": 1}
    assert (
        len(model(content="\U0001f48a" * MAX_DOCUMENT_CHARS, **fields).content)
        == MAX_DOCUMENT_CHARS
    )
    with pytest.raises(ValidationError):
        model(content="\ud800", **fields)
    with pytest.raises(ValidationError):
        IntakeRecordCreate(structured_fields={"notes": "\ud800"})

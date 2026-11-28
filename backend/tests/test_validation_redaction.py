"""SEC-009: credential-safe validation with existing registration semantics.

Registration is administrator-only (AUD-006). These boundary tests replace
only ``get_current_user``; the real ``require_admin`` check still runs.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints.auth import router
from app.core.exception_handlers import register_exception_handlers
from app.core.middleware import correlation_id_middleware
from app.core.validation_errors import safe_validation_details
from app.dependencies.auth import get_current_user
from app.dependencies.services import get_auth_service
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.user import UserCreate
from app.security.password import verify_password
from app.services.auth_service import AuthService


@pytest.fixture
def registration_boundary(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Mock, Mock]:
    repository = Mock()

    def create_user(**fields):
        return User(id=uuid.uuid4(), is_active=True, created_at=datetime.now(UTC), **fields)

    repository.create.side_effect = create_user
    monkeypatch.setattr("app.services.auth_service.UserRepository", lambda session: repository)
    audit = Mock()
    monkeypatch.setattr("app.services.audit_service.AuditService.record", audit)
    service = AuthService(Mock())
    app = FastAPI()
    register_exception_handlers(app)
    app.middleware("http")(correlation_id_middleware)
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_auth_service] = lambda: service
    caller = User(
        id=uuid.uuid4(),
        email="synthetic.admin@example.com",
        password_hash="unused",
        full_name="Synthetic Admin",
        role=UserRole.ADMIN,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    app.dependency_overrides[get_current_user] = lambda: caller
    return TestClient(app, raise_server_exceptions=False), repository, audit


@pytest.mark.parametrize("kind", ["short", "long", "list", "object", "null", "integer"])
def test_malformed_password_never_reflects_credentials_or_invokes_persistence(
    registration_boundary: tuple[TestClient, Mock, Mock],
    caplog: pytest.LogCaptureFixture,
    kind: str,
) -> None:
    client, repository, audit = registration_boundary
    marker = "SEC009_Unique_Not_For_Output_" + uuid.uuid4().hex
    value = {
        "short": "Q7!xy",
        "long": marker * 4,
        "list": [marker],
        "object": {"nested": marker},
        "null": None,
        "integer": 917283,
    }[kind]
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "synthetic@example.com",
            "password": value,
            "full_name": "Synthetic",
            "role": "doctor",
            "password_confirmation": marker,
        },
        headers={"X-Correlation-ID": "sec009-synthetic"},
    )
    assert response.status_code == 422
    assert response.json()["correlation_id"] == "sec009-synthetic"
    details = response.json()["details"]
    assert any(item["loc"][-1] == "password" for item in details)
    protected = all("input" not in item and "ctx" not in item for item in details)
    assert (
        protected
    ), "Sensitive validation details must omit submitted values and exception context"
    rendered = response.text + caplog.text
    safe = marker not in rendered and (not isinstance(value, str) or value not in rendered)
    assert safe, "Credentials must never appear in responses or application logs"
    repository.create.assert_not_called()
    audit.assert_not_called()


@pytest.mark.parametrize(
    "name",
    [
        "password",
        "password_confirmation",
        "confirmPassword",
        "access_token",
        "refreshToken",
        "bearer",
        "bearer_credentials",
        "service_access_token",
        "Authorization",
        "jwt_secret_key",
        "api_key",
        "client_secret",
    ],
)
def test_central_sanitizer_handles_secret_locations_and_parent_inputs(name: str) -> None:
    secret = "SEC009_Unique_Secret_" + uuid.uuid4().hex
    body = {"nested": {name: {"value": secret}}}
    errors = [
        {
            "loc": ("body", "nested", name),
            "type": "value_error",
            "msg": "Rejected " + secret[:20],
            "input": {"value": secret},
            "ctx": {"error": ValueError(secret)},
        },
        {"loc": ("body",), "type": "model_type", "msg": "Invalid model", "input": body},
        {
            "loc": ("body", "email"),
            "type": "value_error",
            "msg": "Invalid value " + secret,
            "input": secret,
        },
    ]
    details = safe_validation_details(errors, body)
    safe = all(
        secret not in text and secret[:20] not in text
        for text in (json.dumps(details), str(details))
    )
    assert safe, "Nested, reflected and contextual credentials must be removed"
    assert all("input" not in detail and "ctx" not in detail for detail in details)
    assert [detail["loc"] for detail in details] == [error["loc"] for error in errors]


def test_non_sensitive_errors_remain_useful(
    registration_boundary: tuple[TestClient, Mock, Mock],
) -> None:
    client, repository, _ = registration_boundary
    secret = "SEC009_Unique_" + uuid.uuid4().hex + "!"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "not-an-email",
            "password": secret,
            "full_name": "Synthetic",
            "role": "doctor",
        },
    )
    assert response.status_code == 422
    detail = next(d for d in response.json()["details"] if d["loc"][-1] == "email")
    assert detail["input"] == "not-an-email" and "email" in detail["msg"]
    safe = secret not in response.text
    assert safe, "Valid passwords must remain write-only when another field is invalid"
    repository.create.assert_not_called()


def test_valid_registration_hashes_password_and_applies_admin_role_policy(
    registration_boundary: tuple[TestClient, Mock, Mock], caplog: pytest.LogCaptureFixture
) -> None:
    client, repository, audit = registration_boundary
    secret = "SEC009_Unique_" + uuid.uuid4().hex + "!"
    payload = {
        "email": "synthetic@example.com",
        "password": secret,
        "full_name": "Synthetic",
        "role": "doctor",
    }
    model = UserCreate.model_validate(payload)
    safe_repr = secret not in repr(model)
    assert safe_repr, "Validated payload repr must not include the password"
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201 and response.json()["role"] == "doctor"
    stored = repository.create.call_args.kwargs
    assert stored["role"] is UserRole.DOCTOR and verify_password(secret, stored["password_hash"])
    safe = secret not in response.text + caplog.text + repr(stored)
    assert safe, "Registration persists a hash and emits no raw password"
    audit.assert_not_called()  # Registration has no audit-writing path in the existing contract.
    repository.reset_mock()
    # An administrator may create another administrator account.
    response = client.post("/api/v1/auth/register", json={**payload, "role": "admin"})
    assert response.status_code == 201 and response.json()["role"] == "admin"
    assert repository.create.call_args.kwargs["role"] is UserRole.ADMIN
    assert secret not in response.text + caplog.text


def test_credential_values_cannot_hide_in_error_metadata() -> None:
    secret = "SEC009_Metadata_" + uuid.uuid4().hex
    details = safe_validation_details(
        [{"loc": ("body", "field", secret), "type": secret, "msg": "Invalid value"}],
        {"password": secret},
    )
    safe = secret not in json.dumps(details)
    assert safe, "Dynamic error locations/types must not expose credentials"
    assert details[0]["loc"][-1] == "[REDACTED]"
    assert details[0]["type"] == "validation_error"

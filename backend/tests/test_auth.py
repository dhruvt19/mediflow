"""Authentication tests: administrator-only registration, login, current-user resolution."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.security.jwt import create_access_token
from app.security.password import hash_password
from tests.conftest import TEST_PASSWORD, auth_header, settings

# --- Registration (administrator-only, AUD-006) -----------------------------


def _new_account(**changes: str) -> dict[str, str]:
    return {
        "email": "new.doctor@mediflow.example.com",
        "password": "AnotherStrongPass1",
        "full_name": "Dr. New",
        "role": "doctor",
        **changes,
    }


def test_register_creates_a_user(client: TestClient, admin_user: User) -> None:
    response = client.post(
        "/api/v1/auth/register", json=_new_account(), headers=auth_header(admin_user)
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "new.doctor@mediflow.example.com"
    assert body["role"] == "doctor"
    assert body["is_active"] is True
    assert "password" not in body
    assert "password_hash" not in body

    login = client.post(
        "/api/v1/auth/login",
        data={"username": body["email"], "password": "AnotherStrongPass1"},
    )
    assert login.status_code == 200


def test_admin_can_create_another_admin(client: TestClient, admin_user: User) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json=_new_account(email="second.admin@mediflow.example.com", role="admin"),
        headers=auth_header(admin_user),
    )

    assert response.status_code == 201
    assert response.json()["role"] == "admin"


def test_register_without_a_token_is_unauthorized(client: TestClient, db_session: Session) -> None:
    response = client.post("/api/v1/auth/register", json=_new_account())

    assert response.status_code == 401
    assert UserRepository(db_session).get_by_email("new.doctor@mediflow.example.com") is None


def test_register_with_an_invalid_token_is_unauthorized(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json=_new_account(),
        headers={"Authorization": "Bearer not-a-real-token"},
    )

    assert response.status_code == 401
    assert response.json()["error_code"] == "invalid_token"


def test_register_by_a_doctor_is_forbidden(
    client: TestClient, db_session: Session, doctor_user: User
) -> None:
    for role in ("doctor", "admin"):
        response = client.post(
            "/api/v1/auth/register",
            json=_new_account(role=role),
            headers=auth_header(doctor_user),
        )
        assert response.status_code == 403
        assert response.json()["error_code"] == "permission_denied"
    assert UserRepository(db_session).get_by_email("new.doctor@mediflow.example.com") is None


def test_register_rejects_duplicate_email(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json=_new_account(email=doctor_user.email, full_name="Dr. Duplicate"),
        headers=auth_header(admin_user),
    )

    assert response.status_code == 409
    body = response.json()
    assert body["error_code"] == "duplicate_email"
    assert "correlation_id" in body


def test_register_rejects_weak_password(client: TestClient, admin_user: User) -> None:
    for password in ("short", "password", "password123", "abcdefghijkl", "NewDoctor-2026x"):
        response = client.post(
            "/api/v1/auth/register",
            json=_new_account(email="newdoctor@mediflow.example.com", password=password),
            headers=auth_header(admin_user),
        )
        assert response.status_code == 422, password


def test_existing_weak_password_still_logs_in(client: TestClient, db_session: Session) -> None:
    """The new-password policy never applies at login (demo accounts keep working)."""

    legacy = User(
        email="legacy.doctor@mediflow.example.com",
        password_hash=hash_password("password"),
        full_name="Dr. Legacy",
        role=UserRole.DOCTOR,
        is_active=True,
    )
    db_session.add(legacy)
    db_session.commit()

    response = client.post(
        "/api/v1/auth/login",
        data={"username": legacy.email, "password": "password"},
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"


# --- Login -----------------------------------------------------------------


def test_login_with_valid_credentials_returns_token(client: TestClient, doctor_user: User) -> None:
    response = client.post(
        "/api/v1/auth/login",
        data={"username": doctor_user.email, "password": TEST_PASSWORD},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str) and body["access_token"]


def test_login_with_wrong_password_is_rejected(client: TestClient, doctor_user: User) -> None:
    response = client.post(
        "/api/v1/auth/login",
        data={"username": doctor_user.email, "password": "definitely-wrong"},
    )

    assert response.status_code == 401
    assert response.json()["error_code"] == "invalid_credentials"


def test_login_with_unknown_email_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        data={"username": "nobody@mediflow.example.com", "password": "whatever123"},
    )

    assert response.status_code == 401
    assert response.json()["error_code"] == "invalid_credentials"


def test_login_with_inactive_user_is_rejected(client: TestClient, inactive_user: User) -> None:
    response = client.post(
        "/api/v1/auth/login",
        data={"username": inactive_user.email, "password": TEST_PASSWORD},
    )

    assert response.status_code == 403
    assert response.json()["error_code"] == "inactive_user"


# --- Current user / token validation ---------------------------------------


def test_read_current_user_with_valid_token(client: TestClient, doctor_user: User) -> None:
    response = client.get("/api/v1/users/me", headers=auth_header(doctor_user))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == doctor_user.email
    assert body["role"] == "doctor"


def test_read_current_user_without_token_is_unauthorized(client: TestClient) -> None:
    response = client.get("/api/v1/users/me")

    assert response.status_code == 401


def test_read_current_user_with_malformed_token_is_unauthorized(client: TestClient) -> None:
    response = client.get("/api/v1/users/me", headers={"Authorization": "Bearer not-a-real-token"})

    assert response.status_code == 401
    assert response.json()["error_code"] == "invalid_token"


def test_read_current_user_with_expired_token_is_unauthorized(
    client: TestClient, doctor_user: User
) -> None:
    expired_token = create_access_token(
        user_id=doctor_user.id,
        role=doctor_user.role,
        settings=settings,
        expires_delta=timedelta(seconds=-1),
    )

    response = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {expired_token}"})

    assert response.status_code == 401
    assert response.json()["error_code"] == "invalid_token"


def test_read_current_user_with_deactivated_account_is_forbidden(
    client: TestClient, db_session: Session, doctor_user: User
) -> None:
    headers = auth_header(doctor_user)

    doctor_user.is_active = False
    db_session.add(doctor_user)
    db_session.commit()

    response = client.get("/api/v1/users/me", headers=headers)

    assert response.status_code == 403
    assert response.json()["error_code"] == "inactive_user"


def test_token_for_deleted_user_is_unauthorized(client: TestClient) -> None:
    """A structurally valid token whose subject no longer exists must be
    rejected rather than crashing the request."""

    import uuid

    token = create_access_token(user_id=uuid.uuid4(), role=UserRole.DOCTOR, settings=settings)

    response = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["error_code"] == "invalid_token"

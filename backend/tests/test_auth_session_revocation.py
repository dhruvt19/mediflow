"""AUD-041: server-side logout, "sign out everywhere", and per-account lockout."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audit_event import AuditEvent
from app.models.enums import AuditAction
from app.models.revoked_access_token import RevokedAccessToken
from app.models.user import User
from tests.conftest import TEST_PASSWORD

ME = "/api/v1/users/me"


def _login(client: TestClient, user: User, password: str = TEST_PASSWORD):
    return client.post("/api/v1/auth/login", data={"username": user.email, "password": password})


def _bearer(response) -> dict[str, str]:
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


# --- logout --------------------------------------------------------------------


def test_logout_revokes_the_token_server_side(
    client: TestClient, db_session: Session, doctor_user: User
) -> None:
    headers = _bearer(_login(client, doctor_user))
    assert client.get(ME, headers=headers).status_code == 200

    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204

    refused = client.get(ME, headers=headers)
    assert refused.status_code == 401
    assert refused.json()["error_code"] == "invalid_token"
    assert db_session.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.actor_id == doctor_user.id,
            AuditEvent.action == AuditAction.AUTH_LOGGED_OUT.value,
        )
    )


def test_logout_leaves_other_sessions_signed_in(client: TestClient, doctor_user: User) -> None:
    first = _bearer(_login(client, doctor_user))
    second = _bearer(_login(client, doctor_user))

    client.post("/api/v1/auth/logout", headers=first)

    assert client.get(ME, headers=first).status_code == 401
    assert client.get(ME, headers=second).status_code == 200


def test_logging_out_twice_is_harmless_and_expired_rows_are_purged(
    client: TestClient, db_session: Session, doctor_user: User
) -> None:
    stale = RevokedAccessToken(
        jti="f" * 32, user_id=doctor_user.id, expires_at=datetime.now(UTC) - timedelta(hours=1)
    )
    db_session.add(stale)
    db_session.flush()
    headers = _bearer(_login(client, doctor_user))

    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 401
    assert db_session.get(RevokedAccessToken, "f" * 32) is None


def test_logout_requires_a_valid_token(client: TestClient) -> None:
    assert client.post("/api/v1/auth/logout").status_code == 401


# --- sign out everywhere -------------------------------------------------------


def test_logout_all_revokes_every_session(
    client: TestClient, db_session: Session, doctor_user: User
) -> None:
    first = _bearer(_login(client, doctor_user))
    second = _bearer(_login(client, doctor_user))

    assert client.post("/api/v1/auth/logout-all", headers=first).status_code == 204

    assert client.get(ME, headers=first).status_code == 401
    assert client.get(ME, headers=second).status_code == 401
    db_session.refresh(doctor_user)
    assert doctor_user.token_version == 1
    fresh = _bearer(_login(client, doctor_user))
    assert client.get(ME, headers=fresh).status_code == 200


# --- lockout -------------------------------------------------------------------


def test_repeated_wrong_passwords_lock_the_account(
    client: TestClient, db_session: Session, doctor_user: User
) -> None:
    threshold = get_settings().login_lockout_threshold
    for _ in range(threshold):
        wrong = _login(client, doctor_user, password="Wrong-password-123")
        assert wrong.status_code == 401

    locked = _login(client, doctor_user)
    # Same response as a wrong password: the lock confirms nothing.
    assert locked.status_code == 401
    assert locked.json()["error_code"] == wrong.json()["error_code"]
    assert locked.json()["message"] == wrong.json()["message"]
    db_session.refresh(doctor_user)
    assert doctor_user.locked_until is not None
    assert db_session.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.entity_id == doctor_user.id,
            AuditEvent.action == AuditAction.AUTH_ACCOUNT_LOCKED.value,
        )
    )


def test_the_lock_expires_and_a_success_resets_the_count(
    client: TestClient, db_session: Session, doctor_user: User
) -> None:
    doctor_user.locked_until = datetime.now(UTC) - timedelta(seconds=1)
    doctor_user.failed_login_count = 2
    db_session.flush()

    assert _login(client, doctor_user).status_code == 200

    db_session.refresh(doctor_user)
    assert doctor_user.failed_login_count == 0
    assert doctor_user.locked_until is None


def test_fewer_failures_than_the_threshold_do_not_lock(
    client: TestClient, db_session: Session, doctor_user: User
) -> None:
    for _ in range(get_settings().login_lockout_threshold - 1):
        assert _login(client, doctor_user, password="Wrong-password-123").status_code == 401

    assert _login(client, doctor_user).status_code == 200

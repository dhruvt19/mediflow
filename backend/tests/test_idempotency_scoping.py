"""AUD-040: idempotency keys are scoped to the caller and expire."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.jobs.purge_expired import ExpiredRowPurger
from app.models.enums import UserRole
from app.models.idempotency_key import IdempotencyKey
from app.models.revoked_access_token import RevokedAccessToken
from app.models.user import User
from app.services.idempotency_service import IdempotencyService
from tests.conftest import auth_header
from tests.raw_factories import make_user


def _patient(tag: str) -> dict[str, str]:
    return {
        "first_name": "Scoped",
        "last_name": f"Key-{tag}",
        "date_of_birth": "1985-04-12",
        "sex": "female",
        "phone_number": f"+91-90000-{uuid.uuid4().int % 100000:05d}",
    }


def test_the_same_key_from_two_users_never_replays_the_other_users_response(
    client: TestClient, db_session: Session, admin_user: User
) -> None:
    other_admin = make_user(db_session, role=admin_user.role)
    key = f"shared-key-{uuid.uuid4().hex}"

    first = client.post(
        "/api/v1/patients",
        json=_patient("a"),
        headers={**auth_header(admin_user), "Idempotency-Key": key},
    )
    second = client.post(
        "/api/v1/patients",
        json=_patient("b"),
        headers={**auth_header(other_admin), "Idempotency-Key": key},
    )

    assert first.status_code == second.status_code == 201
    assert first.json()["id"] != second.json()["id"]
    assert second.json()["last_name"] == "Key-b"
    callers = set(
        db_session.scalars(
            select(IdempotencyKey.caller_id).where(IdempotencyKey.idempotency_key == key)
        )
    )
    assert callers == {admin_user.id, other_admin.id}


def test_the_same_user_and_key_still_replays(client: TestClient, admin_user: User) -> None:
    headers = {**auth_header(admin_user), "Idempotency-Key": f"retry-{uuid.uuid4().hex}"}
    payload = _patient("retry")

    first = client.post("/api/v1/patients", json=payload, headers=headers)
    retried = client.post("/api/v1/patients", json=payload, headers=headers)

    assert first.status_code == retried.status_code == 201
    assert retried.json() == first.json()


def test_a_key_past_retention_is_not_replayed(raw_session_factory) -> None:
    """Two real connections, as in production: a committed reservation older
    than the retention window is discarded and the request runs afresh.

    (Committed rows are left in the throwaway test database, like the other
    raw-session tests; cleaning them up from a second connection while the
    shared test transaction holds their locks would deadlock.)
    """

    key = f"stale-{uuid.uuid4().hex}"
    endpoint = "POST /api/v1/probe"
    retention = timedelta(hours=get_settings().idempotency_retention_hours)
    with raw_session_factory() as setup:
        caller = make_user(setup, role=UserRole.ADMIN)
        setup.add(
            IdempotencyKey(
                idempotency_key=key,
                endpoint=endpoint,
                caller_id=caller.id,
                request_fingerprint="0" * 64,
                response_status_code=201,
                response_body={"id": "stale-response"},
                created_at=datetime.now(UTC) - retention - timedelta(minutes=5),
            )
        )
        setup.commit()
        caller_id = caller.id

    with raw_session_factory() as session:
        status_code, body = IdempotencyService(session, caller_id=caller_id).run(
            idempotency_key=key,
            endpoint=endpoint,
            request_fingerprint="1" * 64,
            operation=lambda: (201, {"id": "fresh-response"}),
        )

    assert (status_code, body) == (201, {"id": "fresh-response"})
    with raw_session_factory() as check:
        stored = check.scalars(
            select(IdempotencyKey).where(IdempotencyKey.idempotency_key == key)
        ).all()
    assert [row.response_body for row in stored] == [{"id": "fresh-response"}]


def test_purge_job_removes_only_expired_rows(db_session: Session, admin_user: User) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    old_key, new_key = (f"purge-{uuid.uuid4().hex}" for _ in range(2))
    for key, age in (
        (old_key, timedelta(hours=settings.idempotency_retention_hours + 1)),
        (new_key, timedelta(minutes=1)),
    ):
        db_session.add(
            IdempotencyKey(
                idempotency_key=key,
                endpoint="POST /api/v1/patients",
                caller_id=admin_user.id,
                request_fingerprint="0" * 64,
                created_at=now - age,
            )
        )
    db_session.add(
        RevokedAccessToken(jti="e" * 32, user_id=admin_user.id, expires_at=now - timedelta(hours=1))
    )
    db_session.add(
        RevokedAccessToken(jti="d" * 32, user_id=admin_user.id, expires_at=now + timedelta(hours=1))
    )
    db_session.flush()

    report = ExpiredRowPurger(db_session, settings).run()

    assert report.idempotency_keys >= 1 and report.revoked_tokens >= 1
    keys = set(db_session.scalars(select(IdempotencyKey.idempotency_key)))
    assert old_key not in keys and new_key in keys
    assert db_session.get(RevokedAccessToken, "e" * 32) is None
    assert db_session.get(RevokedAccessToken, "d" * 32) is not None

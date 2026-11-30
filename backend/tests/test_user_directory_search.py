"""AUD-033: the admin user directory can be searched, so pickers reach every user."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User
from app.security.password import hash_password
from tests.conftest import auth_header


def _doctor(db_session: Session, full_name: str) -> User:
    user = User(
        email=f"dir.{uuid.uuid4().hex[:8]}@mediflow.example.com",
        password_hash=hash_password("Directory-search-1"),
        full_name=full_name,
        role=UserRole.DOCTOR,
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()
    return user


def _search(client: TestClient, admin: User, term: str) -> list[str]:
    response = client.get(
        "/api/v1/users",
        params={"role": "doctor", "search": term, "limit": 50},
        headers=auth_header(admin),
    )
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


def test_search_matches_name_or_email_case_insensitively(
    client: TestClient, db_session: Session, admin_user: User
) -> None:
    tag = uuid.uuid4().hex[:6]
    target = _doctor(db_session, f"Dr. Ishaan Varma {tag}")
    other = _doctor(db_session, f"Dr. Meera Iyer {tag}")

    assert _search(client, admin_user, f"VARMA {tag}") == [str(target.id)]
    assert str(target.id) in _search(client, admin_user, target.email.split("@")[0].upper())
    assert str(other.id) not in _search(client, admin_user, f"varma {tag}")


def test_like_wildcards_typed_by_a_user_are_literal(
    client: TestClient, db_session: Session, admin_user: User
) -> None:
    tag = uuid.uuid4().hex[:6]
    _doctor(db_session, f"Dr. Plain {tag}")

    assert _search(client, admin_user, f"%{tag}") == []
    assert _search(client, admin_user, f"_lain {tag}") == []


def test_the_directory_stays_admin_only(client: TestClient, doctor_user: User) -> None:
    response = client.get("/api/v1/users", params={"search": "a"}, headers=auth_header(doctor_user))
    assert response.status_code == 403

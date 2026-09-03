"""Tests for the minimal admin-only user directory listing (added to
support the Phase 2 frontend's doctor-selection dropdown)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header


def test_admin_can_list_users(client: TestClient, admin_user: User, doctor_user: User) -> None:
    response = client.get("/api/v1/users", headers=auth_header(admin_user))

    assert response.status_code == 200
    body = response.json()
    ids = {item["id"] for item in body["items"]}
    assert str(doctor_user.id) in ids
    assert str(admin_user.id) in ids


def test_admin_can_filter_users_by_role(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    response = client.get(
        "/api/v1/users", params={"role": "doctor"}, headers=auth_header(admin_user)
    )

    assert response.status_code == 200
    body = response.json()
    assert all(item["role"] == "doctor" for item in body["items"])
    assert str(doctor_user.id) in {item["id"] for item in body["items"]}


def test_doctor_cannot_list_users(client: TestClient, doctor_user: User) -> None:
    response = client.get("/api/v1/users", headers=auth_header(doctor_user))

    assert response.status_code == 403


def test_inactive_user_is_excluded_from_listing(
    client: TestClient, admin_user: User, inactive_user: User
) -> None:
    response = client.get("/api/v1/users", headers=auth_header(admin_user))

    assert response.status_code == 200
    ids = {item["id"] for item in response.json()["items"]}
    assert str(inactive_user.id) not in ids

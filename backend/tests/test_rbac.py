"""Role-based authorization (RBAC) tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header


def test_doctor_can_access_doctor_route(client: TestClient, doctor_user: User) -> None:
    response = client.get("/api/v1/doctor/ping", headers=auth_header(doctor_user))

    assert response.status_code == 200
    assert doctor_user.full_name in response.json()["message"]


def test_admin_can_access_admin_route(client: TestClient, admin_user: User) -> None:
    response = client.get("/api/v1/admin/ping", headers=auth_header(admin_user))

    assert response.status_code == 200
    assert admin_user.full_name in response.json()["message"]


def test_doctor_cannot_access_admin_route(client: TestClient, doctor_user: User) -> None:
    response = client.get("/api/v1/admin/ping", headers=auth_header(doctor_user))

    assert response.status_code == 403
    assert response.json()["error_code"] == "permission_denied"


def test_admin_cannot_access_doctor_route(client: TestClient, admin_user: User) -> None:
    response = client.get("/api/v1/doctor/ping", headers=auth_header(admin_user))

    assert response.status_code == 403
    assert response.json()["error_code"] == "permission_denied"


def test_unauthenticated_request_to_doctor_route_is_unauthorized(client: TestClient) -> None:
    response = client.get("/api/v1/doctor/ping")

    assert response.status_code == 401


def test_unauthenticated_request_to_admin_route_is_unauthorized(client: TestClient) -> None:
    response = client.get("/api/v1/admin/ping")

    assert response.status_code == 401

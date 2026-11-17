"""Tests for the minimal admin-only user directory listing (added to
support the Phase 2 frontend's doctor-selection dropdown)."""

from __future__ import annotations

from uuid import UUID

from fastapi.testclient import TestClient

from app.models.user import User
from app.schemas.pagination import DEFAULT_LIMIT, Page
from app.schemas.user import UserPublic
from tests.conftest import auth_header


def test_admin_can_list_users(client: TestClient, admin_user: User, doctor_user: User) -> None:
    ids: set[UUID] = set()
    offset = 0
    previous: UserPublic | None = None
    while True:
        response = client.get(
            "/api/v1/users", params={"offset": offset}, headers=auth_header(admin_user)
        )
        assert response.status_code == 200
        page = Page[UserPublic].model_validate(response.json())
        assert page.offset == offset
        assert page.limit == DEFAULT_LIMIT
        assert len(page.items) == min(page.limit, max(page.total - offset, 0))
        assert all(item.is_active for item in page.items)
        assert not ids.intersection(item.id for item in page.items)
        for item in page.items:
            if previous is not None and previous.full_name == item.full_name:
                assert previous.id.int < item.id.int
            previous = item
        ids.update(item.id for item in page.items)
        offset += page.limit
        if offset >= page.total:
            break

    assert doctor_user.id in ids
    assert admin_user.id in ids
    assert len(ids) == page.total


def test_admin_can_filter_users_by_role(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    ids: set[UUID] = set()
    offset = 0
    while True:
        response = client.get(
            "/api/v1/users",
            params={"role": "doctor", "offset": offset},
            headers=auth_header(admin_user),
        )
        assert response.status_code == 200
        page = Page[UserPublic].model_validate(response.json())
        assert page.offset == offset
        assert all(item.role.value == "doctor" for item in page.items)
        ids.update(item.id for item in page.items)
        offset += page.limit
        if offset >= page.total:
            break
    assert doctor_user.id in ids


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

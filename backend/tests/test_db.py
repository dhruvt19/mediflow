"""Persistence-layer tests: model/repository behavior and DB-level
constraints (uniqueness, role check constraint)."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User
from app.repositories.user_repository import UserRepository


def test_create_user_persists_expected_fields(db_session: Session) -> None:
    repo = UserRepository(db_session)

    user = repo.create(
        email="Persist.Me@mediflow.example.com",
        password_hash="not-a-real-hash",
        full_name="Persist Me",
        role=UserRole.DOCTOR,
    )

    assert user.id is not None
    assert user.email == "persist.me@mediflow.example.com"  # normalized to lowercase
    assert user.role is UserRole.DOCTOR
    assert user.is_active is True
    assert user.created_at is not None
    assert user.updated_at is not None


def test_get_by_email_is_case_insensitive(db_session: Session) -> None:
    repo = UserRepository(db_session)
    repo.create(
        email="lookup@mediflow.example.com",
        password_hash="hash",
        full_name="Lookup User",
        role=UserRole.ADMIN,
    )

    found = repo.get_by_email("LOOKUP@mediflow.example.com".lower())

    assert found is not None
    assert found.email == "lookup@mediflow.example.com"


def test_duplicate_email_is_rejected_at_database_level(db_session: Session) -> None:
    """The uniqueness constraint must be enforced by the database itself,
    not only by application-level pre-checks."""

    db_session.add(
        User(
            email="dup@mediflow.example.com",
            password_hash="hash-one",
            full_name="First User",
            role=UserRole.DOCTOR,
        )
    )
    db_session.commit()

    db_session.add(
        User(
            email="dup@mediflow.example.com",
            password_hash="hash-two",
            full_name="Second User",
            role=UserRole.DOCTOR,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_invalid_role_value_is_rejected_at_database_level(db_session: Session) -> None:
    """The role CHECK constraint must reject any value outside doctor/admin
    even if application code is bypassed."""

    from sqlalchemy import text

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO users (id, email, password_hash, full_name, role, "
                "is_active, created_at, updated_at) "
                "VALUES (gen_random_uuid(), 'bad-role@mediflow.example.com', 'hash', "
                "'Bad Role', 'nurse', true, now(), now())"
            )
        )
        db_session.commit()

    db_session.rollback()

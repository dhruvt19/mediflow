"""Data-access operations for the ``User`` entity.

Keeping these queries behind a small repository (rather than scattering
``session.query(...)``/``select(...)`` calls through the service layer)
gives us one place to change if the persistence details ever need to, and
one place to unit test against a real database session.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User


class UserRepository:
    """Repository for ``User`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self._session.get(User, user_id)

    def list_paginated(
        self,
        *,
        limit: int,
        offset: int,
        role: UserRole | None = None,
        active_only: bool = True,
    ) -> tuple[list[User], int]:
        """Admin-only utility listing (Phase 2: needed so an admin can pick
        an active doctor when creating an encounter or appointment)."""

        statement = select(User)
        count_statement = select(func.count()).select_from(User)

        if role is not None:
            statement = statement.where(User.role == role)
            count_statement = count_statement.where(User.role == role)
        if active_only:
            statement = statement.where(User.is_active.is_(True))
            count_statement = count_statement.where(User.is_active.is_(True))

        total = self._session.execute(count_statement).scalar_one()
        statement = statement.order_by(User.full_name, User.id).limit(limit).offset(offset)
        items = list(self._session.execute(statement).scalars().all())
        return items, total

    def get_by_email(self, email: str) -> User | None:
        statement = select(User).where(User.email == email.lower())
        return self._session.execute(statement).scalar_one_or_none()

    def create(
        self,
        *,
        email: str,
        password_hash: str,
        full_name: str,
        role: UserRole,
    ) -> User:
        user = User(
            email=email.lower(),
            password_hash=password_hash,
            full_name=full_name,
            role=role,
        )
        self._session.add(user)
        self._session.flush()  # surface IntegrityError (duplicate email) now
        self._session.refresh(user)
        return user

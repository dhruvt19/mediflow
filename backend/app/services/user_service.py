"""User directory business logic.

Phase 2 adds exactly one use case here: an admin needs to pick an active
doctor when creating an encounter or appointment. This is intentionally a
thin read-only service — user *management* (creating/deactivating users)
remains out of Phase 2 scope, same as Phase 1.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User
from app.repositories.user_repository import UserRepository


class UserService:
    """Use cases for reading the user directory."""

    def __init__(self, session: Session) -> None:
        self._users = UserRepository(session)

    def list_users(
        self,
        *,
        limit: int,
        offset: int,
        role: UserRole | None = None,
        search: str | None = None,
    ) -> tuple[list[User], int]:
        return self._users.list_paginated(limit=limit, offset=offset, role=role, search=search)

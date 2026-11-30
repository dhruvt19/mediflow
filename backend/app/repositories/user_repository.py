"""Data-access operations for the ``User`` entity.

Keeping these queries behind a small repository (rather than scattering
``session.query(...)``/``select(...)`` calls through the service layer)
gives us one place to change if the persistence details ever need to, and
one place to unit test against a real database session.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User


def _escape_like(value: str) -> str:
    """Treat ``%`` and ``_`` typed by a user as literal characters (escape ``\\``)."""

    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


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
        search: str | None = None,
    ) -> tuple[list[User], int]:
        """Admin-only utility listing (Phase 2: needed so an admin can pick
        an active doctor when creating an encounter or appointment).

        ``search`` (AUD-033) matches the name or email case-insensitively, so a
        picker can find any user instead of only the first page.
        """

        statement = select(User)
        count_statement = select(func.count()).select_from(User)
        if search:
            pattern = f"%{_escape_like(search.strip().lower())}%"
            matches = or_(
                func.lower(User.full_name).like(pattern, escape="\\"),
                func.lower(User.email).like(pattern, escape="\\"),
            )
            statement = statement.where(matches)
            count_statement = count_statement.where(matches)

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

    # -- single sign-on identity link (AUD-038) ------------------------------

    def get_by_oidc_identity(self, *, issuer: str, subject: str) -> User | None:
        """The user already linked to this identity-provider account, if any."""

        statement = select(User).where(User.oidc_issuer == issuer, User.oidc_subject == subject)
        return self._session.execute(statement).scalar_one_or_none()

    def find_by_email_case_insensitive(self, email: str, *, limit: int = 2) -> list[User]:
        """Users whose email equals ``email`` ignoring case, at most ``limit``.

        Accounts are stored lower-cased, so this normally finds zero or one.
        The default limit of two lets a caller detect (and refuse) rows that
        predate that rule and differ only by case.
        """

        statement = (
            select(User)
            .where(func.lower(User.email) == email.lower())
            .order_by(User.id)
            .limit(limit)
        )
        return list(self._session.execute(statement).scalars().all())

    def link_oidc_identity(self, user_id: uuid.UUID, *, issuer: str, subject: str) -> bool:
        """Link the account to an identity-provider account; ``False`` if already linked.

        One conditional ``UPDATE``: two concurrent first sign-ins cannot both
        link, and an existing link is never overwritten. Linking an account
        that another user already holds raises ``IntegrityError`` (unique
        constraint ``uq_users_oidc_issuer_oidc_subject``).
        """

        statement = (
            update(User)
            .where(User.id == user_id, User.oidc_issuer.is_(None), User.oidc_subject.is_(None))
            .values(oidc_issuer=issuer, oidc_subject=subject)
            .returning(User.id)
        )
        return self._session.execute(statement).scalar_one_or_none() is not None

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

    # -- sign-in protection (AUD-041) ---------------------------------------

    def register_failed_login(
        self, user_id: uuid.UUID, *, threshold: int, lock_for: timedelta, now: datetime
    ) -> datetime | None:
        """Count one failed sign-in atomically; lock the account at ``threshold``.

        A single ``UPDATE`` so concurrent guesses cannot race past the limit.
        Returns the new ``locked_until`` when this failure locked the account,
        otherwise ``None``. Reaching the threshold resets the counter, so the
        account gets a fresh allowance once the lock expires.
        """

        reached = User.failed_login_count + 1 >= threshold
        statement = (
            update(User)
            .where(User.id == user_id)
            .values(
                failed_login_count=case((reached, 0), else_=User.failed_login_count + 1),
                locked_until=case((reached, now + lock_for), else_=User.locked_until),
            )
            .returning(User.locked_until, User.failed_login_count)
        )
        row = self._session.execute(statement).one_or_none()
        if row is None:
            return None
        locked_until, count = row
        just_locked = count == 0 and locked_until is not None and locked_until > now
        return locked_until if just_locked else None

    def reset_failed_logins(self, user_id: uuid.UUID) -> None:
        self._session.execute(
            update(User).where(User.id == user_id).values(failed_login_count=0, locked_until=None)
        )

    def bump_token_version(self, user_id: uuid.UUID) -> int:
        """Invalidate every access token issued to this user; returns the new version."""

        return int(
            self._session.execute(
                update(User)
                .where(User.id == user_id)
                .values(token_version=User.token_version + 1)
                .returning(User.token_version)
            ).scalar_one()
        )

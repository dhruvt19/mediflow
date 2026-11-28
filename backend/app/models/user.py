"""User persistence model.

Phase 1 introduces exactly one domain table: ``users``. Patient, encounter,
clinical-document, appointment, and audit-event tables belong to later
phases and must not be added here.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import UserRole

# native_enum=False stores the role as a VARCHAR + CHECK constraint instead
# of a Postgres-native ENUM type. This keeps adding a new role in a later
# phase a plain data migration rather than an `ALTER TYPE ... ADD VALUE`
# migration, and keeps the column portable across database backends.
# values_callable stores the enum's lowercase `.value` (e.g. "doctor")
# rather than its member name (e.g. "DOCTOR"), matching the value used in
# JWT claims and JSON API responses.
_role_type = Enum(
    UserRole,
    name="user_role",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class User(Base):
    """A doctor or administrator authorized to use MediFlow."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("token_version >= 0", name="token_version_non_negative"),
        CheckConstraint("failed_login_count >= 0", name="failed_login_count_non_negative"),
        # One identity-provider account maps to at most one user (AUD-038).
        UniqueConstraint("oidc_issuer", "oidc_subject", name="uq_users_oidc_issuer_oidc_subject"),
        CheckConstraint(
            "(oidc_issuer IS NULL) = (oidc_subject IS NULL)", name="oidc_link_complete"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(_role_type, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    #: Bumped to revoke every access token issued to this user (AUD-041):
    #: tokens carry the version they were issued under in their ``ver`` claim.
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    #: Consecutive failed sign-ins since the last success or lockout (AUD-041).
    failed_login_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    #: While in the future, sign-in is refused even with the right password.
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: The identity-provider account (``iss`` + ``sub``) linked on the first
    #: single sign-on (AUD-038). Later sign-ins resolve the user by this pair,
    #: never by email again. Both NULL: not linked.
    oidc_issuer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    oidc_subject: Mapped[str | None] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"User(id={self.id!r}, email={self.email!r}, role={self.role!r})"

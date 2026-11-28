"""auth hardening: session revocation and per-account lockout (AUD-041)

Revision ID: b7e2c9d4a1f0
Revises: 5a1f8c3b7d29
Create Date: 2026-11-27 20:10:00.000000

* ``users.token_version`` - bumped to revoke every token of a user at once;
  tokens carry the version they were issued under.
* ``users.failed_login_count`` / ``users.locked_until`` - consecutive failed
  sign-ins and the resulting temporary lock.
* ``revoked_access_tokens`` - ``jti`` of tokens revoked by logout, kept only
  until the token would have expired anyway.

Additive only: existing rows get ``0`` / ``NULL`` and keep working. Access
tokens issued before this release lack the new ``jti``/``ver``/``iss``/``aud``
claims and are refused once the new code runs, so users sign in again once.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7e2c9d4a1f0"
down_revision: str | None = "5a1f8c3b7d29"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "users",
        sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_users_token_version_non_negative"), "users", "token_version >= 0"
    )
    op.create_check_constraint(
        op.f("ck_users_failed_login_count_non_negative"), "users", "failed_login_count >= 0"
    )

    op.create_table(
        "revoked_access_tokens",
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index(op.f("ix_revoked_access_tokens_user_id"), "revoked_access_tokens", ["user_id"])
    op.create_index(
        op.f("ix_revoked_access_tokens_expires_at"), "revoked_access_tokens", ["expires_at"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_revoked_access_tokens_expires_at"), table_name="revoked_access_tokens")
    op.drop_index(op.f("ix_revoked_access_tokens_user_id"), table_name="revoked_access_tokens")
    op.drop_table("revoked_access_tokens")
    op.drop_constraint(
        op.f("ck_users_failed_login_count_non_negative"), "users", type_="check"
    )
    op.drop_constraint(op.f("ck_users_token_version_non_negative"), "users", type_="check")
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_count")
    op.drop_column("users", "token_version")

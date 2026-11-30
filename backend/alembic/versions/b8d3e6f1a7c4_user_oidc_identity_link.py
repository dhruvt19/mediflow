"""single sign-on: link users to their identity-provider account (AUD-038)

Revision ID: b8d3e6f1a7c4
Revises: a1f4c7e9d2b6
Create Date: 2026-11-28 12:00:00.000000

* ``users.oidc_issuer`` / ``users.oidc_subject`` - the identity-provider
  account (``iss`` + ``sub`` of its ID tokens) linked on the user's first
  single sign-on. Later sign-ins resolve the user by this pair, not by email.
* ``uq_users_oidc_issuer_oidc_subject`` - one provider account maps to at most
  one user. NULLs are distinct, so any number of users can be unlinked.
* ``ck_users_oidc_link_complete`` - both columns are set, or neither is.

Additive only: existing rows get NULL (not linked) and keep signing in with
their password.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8d3e6f1a7c4"
down_revision: str | None = "a1f4c7e9d2b6"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("oidc_issuer", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("oidc_subject", sa.String(length=255), nullable=True))
    op.create_unique_constraint(
        op.f("uq_users_oidc_issuer_oidc_subject"), "users", ["oidc_issuer", "oidc_subject"]
    )
    op.create_check_constraint(
        op.f("ck_users_oidc_link_complete"),
        "users",
        "(oidc_issuer IS NULL) = (oidc_subject IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_users_oidc_link_complete"), "users", type_="check")
    op.drop_constraint(op.f("uq_users_oidc_issuer_oidc_subject"), "users", type_="unique")
    op.drop_column("users", "oidc_subject")
    op.drop_column("users", "oidc_issuer")

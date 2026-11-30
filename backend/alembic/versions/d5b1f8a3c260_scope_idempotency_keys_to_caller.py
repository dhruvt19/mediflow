"""scope idempotency keys to the caller and index them for purging (AUD-040)

Revision ID: d5b1f8a3c260
Revises: c4a9e2f71b3d
Create Date: 2026-11-27 20:45:00.000000

Keys were unique per ``(idempotency_key, endpoint)`` only, so a second user
sending the same key value received the first user's stored response - which
can contain patient data - and records were kept forever.

* ``caller_id`` (the authenticated user) joins the unique key. Existing rows
  keep ``caller_id = NULL`` and stay unique among themselves through
  ``NULLS NOT DISTINCT`` (PostgreSQL 15+); they age out with the purge job.
* ``created_at`` is indexed for ``python -m app.jobs.purge_expired``.

Additive: no rows are rewritten or deleted by this migration.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5b1f8a3c260"
down_revision: str | None = "c4a9e2f71b3d"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.add_column("idempotency_keys", sa.Column("caller_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_idempotency_keys_caller_id_users"),
        "idempotency_keys",
        "users",
        ["caller_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("uq_idempotency_keys_key_endpoint", "idempotency_keys", type_="unique")
    op.create_unique_constraint(
        op.f("uq_idempotency_keys_key_endpoint_caller"),
        "idempotency_keys",
        ["idempotency_key", "endpoint", "caller_id"],
        postgresql_nulls_not_distinct=True,
    )
    op.create_index(op.f("ix_idempotency_keys_created_at"), "idempotency_keys", ["created_at"])
    # The unique key leads with idempotency_key, so the FK needs its own index.
    op.create_index(op.f("ix_idempotency_keys_caller_id"), "idempotency_keys", ["caller_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_idempotency_keys_caller_id"), table_name="idempotency_keys")
    op.drop_index(op.f("ix_idempotency_keys_created_at"), table_name="idempotency_keys")
    op.drop_constraint(
        op.f("uq_idempotency_keys_key_endpoint_caller"), "idempotency_keys", type_="unique"
    )
    # Scoped rows can repeat a (key, endpoint) pair across callers; keep one
    # row per pair so the narrower legacy constraint can be restored.
    op.execute(
        """
        DELETE FROM idempotency_keys a USING idempotency_keys b
        WHERE a.idempotency_key = b.idempotency_key
          AND a.endpoint = b.endpoint
          AND a.created_at > b.created_at
        """
    )
    op.create_unique_constraint(
        "uq_idempotency_keys_key_endpoint", "idempotency_keys", ["idempotency_key", "endpoint"]
    )
    op.drop_constraint(
        op.f("fk_idempotency_keys_caller_id_users"), "idempotency_keys", type_="foreignkey"
    )
    op.drop_column("idempotency_keys", "caller_id")

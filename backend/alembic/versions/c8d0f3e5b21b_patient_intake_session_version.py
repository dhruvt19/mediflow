"""Phase 11A hardening: optimistic concurrency for patient intake sessions.

Adds a ``version`` column mirroring ``clinical_documents.version`` so state
mutations are written as ``UPDATE ... WHERE id = :id AND version = :expected``
and concurrent requests can no longer overwrite each other's intake state.

Additive: no existing column is altered and all existing rows are given
``version = 1``, which is what the ORM's ``default=1`` would have produced.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "c8d0f3e5b21b"
down_revision: str | None = "b7c9e2d4a11a"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "patient_intake_sessions",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    op.drop_column("patient_intake_sessions", "version")

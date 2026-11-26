"""create patient_file_deletions table

Revision ID: 8e4a2c6d9b13
Revises: 6b2d8f4a1c70
Create Date: 2026-11-26 00:01:00.000000

Stage 3, finding A10. A transactional tombstone and outbox job for removing an
attachment's stored bytes *after* the catalogue-row deletion and its audit
event have committed. ``stored_filename`` is unique: one object gets one job.
See ``app.models.patient_file_deletion`` and
``docs/stage-3/ATTACHMENT_STORAGE_PROTOCOL.md``.

Additive only: no existing table or row is changed.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8e4a2c6d9b13"
down_revision: str | None = "6b2d8f4a1c70"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        "patient_file_deletions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_file_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("requested_by_id", sa.Uuid(), nullable=False),
        sa.Column(
            "state",
            sa.Enum(
                "pending",
                "completed",
                "blocked",
                name="patient_file_deletion_state",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(length=100), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("attempts >= 0", name="attempts_nonnegative"),
        sa.CheckConstraint("size_bytes >= 0", name="size_bytes_nonnegative"),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_patient_file_deletions_patient_id_patients"),
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_id"],
            ["users.id"],
            name=op.f("fk_patient_file_deletions_requested_by_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_file_deletions")),
        sa.UniqueConstraint(
            "stored_filename", name=op.f("uq_patient_file_deletions_stored_filename")
        ),
    )
    op.create_index(
        op.f("ix_patient_file_deletions_patient_id"),
        "patient_file_deletions",
        ["patient_id"],
    )
    op.create_index(
        "ix_patient_file_deletions_state_created_at",
        "patient_file_deletions",
        ["state", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_patient_file_deletions_state_created_at", table_name="patient_file_deletions")
    op.drop_index(op.f("ix_patient_file_deletions_patient_id"), table_name="patient_file_deletions")
    op.drop_table("patient_file_deletions")

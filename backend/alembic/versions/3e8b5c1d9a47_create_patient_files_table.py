"""create patient_files table

Revision ID: 3e8b5c1d9a47
Revises: 9d4f2a71c0b3
Create Date: 2026-09-30 00:01:00.000000

The catalogue of patient file attachments. The bytes themselves are stored
outside the database behind ``app.services.file_storage``; this table holds
the metadata, the measured size, and the SHA-256 that makes a later download
verifiable against what was uploaded.

``stored_filename`` is UNIQUE because one stored object is described by at
most one row — a row that shared its object with another would make deleting
one attachment silently destroy the other.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3e8b5c1d9a47"
down_revision: str | None = "9d4f2a71c0b3"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        "patient_files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("encounter_id", sa.Uuid(), nullable=True),
        sa.Column(
            "category",
            sa.Enum(
                "medication",
                "lab_result",
                "imaging",
                "referral",
                "consent",
                "other",
                name="patient_file_category",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("uploaded_by_id", sa.Uuid(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["encounter_id"],
            ["encounters.id"],
            name=op.f("fk_patient_files_encounter_id_encounters"),
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patients.id"], name=op.f("fk_patient_files_patient_id_patients")
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by_id"], ["users.id"], name=op.f("fk_patient_files_uploaded_by_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_files")),
        sa.UniqueConstraint(
            "stored_filename", name=op.f("uq_patient_files_stored_filename")
        ),
    )
    op.create_index(
        op.f("ix_patient_files_patient_id"), "patient_files", ["patient_id"], unique=False
    )
    op.create_index(
        op.f("ix_patient_files_sha256"), "patient_files", ["sha256"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_patient_files_sha256"), table_name="patient_files")
    op.drop_index(op.f("ix_patient_files_patient_id"), table_name="patient_files")
    op.drop_table("patient_files")

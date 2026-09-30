"""create medication_records table

Revision ID: 9d4f2a71c0b3
Revises: f2a3b4c5d62c
Create Date: 2026-09-30 00:00:00.000000

A patient's medication history becomes a structured, queryable record instead
of a free-text intake field — see ``app.models.medication_record``.

The ``medication_records_date_range`` CHECK is duplicated from the SQLAlchemy
model on purpose (see ``app.models.appointment`` for why this project
duplicates rather than shares): ``Base.metadata.create_all`` — used by the
test suite's schema-setup fixture instead of running real migrations — must
enforce the same invariant the production schema does.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9d4f2a71c0b3"
down_revision: str | None = "f2a3b4c5d62c"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        "medication_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("encounter_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("strength", sa.String(length=100), nullable=True),
        sa.Column("dose", sa.String(length=255), nullable=True),
        sa.Column("route", sa.String(length=50), nullable=True),
        sa.Column("frequency", sa.String(length=100), nullable=True),
        sa.Column("indication", sa.String(length=500), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "on_hold",
                "stopped",
                "completed",
                name="medication_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("prescribed_by_id", sa.Uuid(), nullable=True),
        sa.Column("notes", sa.String(length=2000), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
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
        sa.CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="medication_records_date_range",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_medication_records_created_by_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["encounter_id"],
            ["encounters.id"],
            name=op.f("fk_medication_records_encounter_id_encounters"),
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_medication_records_patient_id_patients"),
        ),
        sa.ForeignKeyConstraint(
            ["prescribed_by_id"],
            ["users.id"],
            name=op.f("fk_medication_records_prescribed_by_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_medication_records")),
    )
    op.create_index(
        op.f("ix_medication_records_patient_id"),
        "medication_records",
        ["patient_id"],
        unique=False,
    )
    op.create_index(
        "ix_medication_records_patient_id_status",
        "medication_records",
        ["patient_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_medication_records_patient_id_status", table_name="medication_records"
    )
    op.drop_index(
        op.f("ix_medication_records_patient_id"), table_name="medication_records"
    )
    op.drop_table("medication_records")

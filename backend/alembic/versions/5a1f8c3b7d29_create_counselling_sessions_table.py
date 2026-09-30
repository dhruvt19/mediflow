"""create counselling_sessions table

Revision ID: 5a1f8c3b7d29
Revises: 7c2d9e4a1b68
Create Date: 2026-09-30 00:03:00.000000

A patient's counselling history: what was discussed, and what the counsellor
observed about the patient's understanding — see
``app.models.counselling_session``.

``counsellor_id`` and ``recorded_by_id`` are deliberately separate foreign
keys to ``users``: the person who delivered the session is frequently not the
person who typed it up, and conflating them would make the record claim
something no one said.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5a1f8c3b7d29"
down_revision: str | None = "7c2d9e4a1b68"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        "counselling_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("encounter_id", sa.Uuid(), nullable=True),
        sa.Column("topic", sa.String(length=255), nullable=False),
        sa.Column(
            "category",
            sa.Enum(
                "medication",
                "lifestyle",
                "diet",
                "disease_education",
                "procedure_consent",
                "discharge",
                "other",
                name="counselling_category",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column(
            "format",
            sa.Enum(
                "in_person",
                "phone",
                "video",
                "written",
                name="counselling_format",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("session_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("counsellor_id", sa.Uuid(), nullable=False),
        sa.Column("summary", sa.String(length=4000), nullable=False),
        sa.Column(
            "understanding",
            sa.Enum(
                "understood",
                "partially_understood",
                "needs_follow_up",
                name="counselling_outcome",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("materials_provided", sa.String(length=1000), nullable=True),
        sa.Column(
            "follow_up_required", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
        sa.Column("follow_up_notes", sa.String(length=2000), nullable=True),
        sa.Column("recorded_by_id", sa.Uuid(), nullable=False),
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
            "duration_minutes > 0", name="counselling_sessions_duration_positive"
        ),
        sa.ForeignKeyConstraint(
            ["counsellor_id"],
            ["users.id"],
            name=op.f("fk_counselling_sessions_counsellor_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["encounter_id"],
            ["encounters.id"],
            name=op.f("fk_counselling_sessions_encounter_id_encounters"),
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_counselling_sessions_patient_id_patients"),
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_id"],
            ["users.id"],
            name=op.f("fk_counselling_sessions_recorded_by_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_counselling_sessions")),
    )
    op.create_index(
        op.f("ix_counselling_sessions_patient_id"),
        "counselling_sessions",
        ["patient_id"],
        unique=False,
    )
    op.create_index(
        "ix_counselling_sessions_patient_id_session_date",
        "counselling_sessions",
        ["patient_id", "session_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_counselling_sessions_patient_id_session_date",
        table_name="counselling_sessions",
    )
    op.drop_index(
        op.f("ix_counselling_sessions_patient_id"), table_name="counselling_sessions"
    )
    op.drop_table("counselling_sessions")

"""Phase 11A: patient intake sessions.

Adds the persisted progressive-questioning state machine. The change is
additive: existing tables, columns and data are untouched. No patient-identity
constraint is introduced - see the note on ``app.models.patient.Patient`` for
why a hard UNIQUE index there would be both ineffective and unsafe.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7c9e2d4a11a"
down_revision: str | None = "f3b7c1a84e20"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "patient_intake_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id"), nullable=True),
        sa.Column(
            "encounter_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("encounters.id"), nullable=True
        ),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('identifying','needs_demographics','needs_symptoms',"
            "'questioning','ready_for_review','completed','abandoned')",
            # Named to match what the SQLAlchemy model's Enum constraint
            # generates, so the migrated schema and the test schema are
            # identical (the metadata naming convention prefixes this with
            # "ck_<table_name>_").
            name="patient_intake_session_status",
        ),
    )
    op.create_index(
        "ix_patient_intake_sessions_patient_id", "patient_intake_sessions", ["patient_id"]
    )
    op.create_index(
        "ix_patient_intake_sessions_encounter_id", "patient_intake_sessions", ["encounter_id"]
    )
    op.create_index(
        "ix_patient_intake_sessions_correlation_id",
        "patient_intake_sessions",
        ["correlation_id"],
    )

    # Identity uniqueness is intentionally NOT enforced with a hard UNIQUE
    # constraint - see the note on ``app.models.patient.Patient``. Those
    # columns are unnormalised free text, so such a constraint would catch only
    # byte-identical repeats while missing the formatting/case variants the
    # matcher does catch, and would hard-block a genuinely distinct person who
    # shares a name, date of birth and household phone. Duplicate-patient
    # avoidance is the matcher's job (typed ``DuplicatePatientError``) plus the
    # idempotency layer for retried requests.


def downgrade() -> None:
    op.drop_index("ix_patient_intake_sessions_correlation_id", table_name="patient_intake_sessions")
    op.drop_index("ix_patient_intake_sessions_encounter_id", table_name="patient_intake_sessions")
    op.drop_index("ix_patient_intake_sessions_patient_id", table_name="patient_intake_sessions")
    op.drop_table("patient_intake_sessions")
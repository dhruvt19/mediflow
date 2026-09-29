"""Phase 11B: pre-visit summaries.

Adds one append-only table. Purely additive: no existing table, column,
constraint or row is touched.

The append-only trigger mirrors ``audit_events``. A generated summary is shown
to a clinician exactly as generated, so in-place mutation is not a supported
operation - regenerating produces a new row instead.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d9e1f4b6c31c"
down_revision: str | None = "c8d0f3e5b21b"
branch_labels: str | None = None
depends_on: str | None = None

_APPEND_ONLY_TRIGGER = """
CREATE OR REPLACE FUNCTION prevent_pre_visit_summary_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'pre_visit_summaries is append-only: % is not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_pre_visit_summaries_immutable ON pre_visit_summaries;

CREATE TRIGGER trg_pre_visit_summaries_immutable
    BEFORE UPDATE OR DELETE ON pre_visit_summaries
    FOR EACH ROW EXECUTE FUNCTION prevent_pre_visit_summary_mutation();
"""

_DROP_TRIGGER = """
DROP TRIGGER IF EXISTS trg_pre_visit_summaries_immutable ON pre_visit_summaries;
DROP FUNCTION IF EXISTS prevent_pre_visit_summary_mutation();
"""


def upgrade() -> None:
    op.create_table(
        "pre_visit_summaries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "patient_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("patients.id"),
            nullable=False,
        ),
        sa.Column(
            "encounter_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("encounters.id"),
            nullable=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("generation_status", sa.String(length=32), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=True),
        sa.Column("assertion_lexicon_version", sa.String(length=32), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "generation_status IN ('generated','degraded','failed')",
            name="pre_visit_summary_generation_status",
        ),
    )
    op.create_index("ix_pre_visit_summaries_patient_id", "pre_visit_summaries", ["patient_id"])
    op.create_index("ix_pre_visit_summaries_encounter_id", "pre_visit_summaries", ["encounter_id"])
    op.create_index(
        "ix_pre_visit_summaries_correlation_id", "pre_visit_summaries", ["correlation_id"]
    )
    op.execute(_APPEND_ONLY_TRIGGER)


def downgrade() -> None:
    op.execute(_DROP_TRIGGER)
    op.drop_index("ix_pre_visit_summaries_correlation_id", table_name="pre_visit_summaries")
    op.drop_index("ix_pre_visit_summaries_encounter_id", table_name="pre_visit_summaries")
    op.drop_index("ix_pre_visit_summaries_patient_id", table_name="pre_visit_summaries")
    op.drop_table("pre_visit_summaries")

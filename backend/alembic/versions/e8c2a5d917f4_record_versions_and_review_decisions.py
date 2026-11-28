"""optimistic concurrency on editable records; review decisions as domain rows (AUD-050)

Revision ID: e8c2a5d917f4
Revises: d5b1f8a3c260
Create Date: 2026-11-27 21:10:00.000000

* ``version`` on patients, intake_records, medication_records and
  counselling_sessions. Existing rows start at 1. Edits must name the version
  they were made against, and SQLAlchemy's ``version_id_col`` makes every
  UPDATE conditional on it, so concurrent edits cannot silently overwrite each
  other.
* ``UNIQUE (patient_id, version)`` on pre_visit_summaries - the backstop for
  the per-patient lock now taken when numbering a summary. (Checked on the
  demo database before writing this migration: no duplicate pairs.)
* ``workflow_review_decisions`` - the clinician's approve/reject decision and
  free-text reason on an AI draft, which until now existed only inside the
  append-only audit trail where it could never be corrected or erased.

Additive only.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e8c2a5d917f4"
down_revision: str | None = "d5b1f8a3c260"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None

VERSIONED_TABLES: tuple[str, ...] = (
    "patients",
    "intake_records",
    "medication_records",
    "counselling_sessions",
)


def upgrade() -> None:
    for table in VERSIONED_TABLES:
        op.add_column(
            table,
            sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        )

    op.create_unique_constraint(
        op.f("uq_pre_visit_summaries_patient_version"),
        "pre_visit_summaries",
        ["patient_id", "version"],
    )

    op.create_table(
        "workflow_review_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("encounter_id", sa.Uuid(), nullable=False),
        sa.Column("revision_id", sa.Uuid(), nullable=True),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("regenerate", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reason", sa.String(length=2000), nullable=True),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["encounter_id"],
            ["encounters.id"],
            name=op.f("fk_workflow_review_decisions_encounter_id_encounters"),
        ),
        sa.ForeignKeyConstraint(
            ["revision_id"],
            ["document_revisions.id"],
            name=op.f("fk_workflow_review_decisions_revision_id_document_revisions"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name=op.f("fk_workflow_review_decisions_reviewer_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_review_decisions")),
    )
    for column in ("workflow_id", "encounter_id", "revision_id", "reviewer_id"):
        op.create_index(
            op.f(f"ix_workflow_review_decisions_{column}"), "workflow_review_decisions", [column]
        )


def downgrade() -> None:
    for column in ("reviewer_id", "revision_id", "encounter_id", "workflow_id"):
        op.drop_index(
            op.f(f"ix_workflow_review_decisions_{column}"), table_name="workflow_review_decisions"
        )
    op.drop_table("workflow_review_decisions")
    op.drop_constraint(
        op.f("uq_pre_visit_summaries_patient_version"), "pre_visit_summaries", type_="unique"
    )
    for table in reversed(VERSIONED_TABLES):
        op.drop_column(table, "version")

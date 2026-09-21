"""create document_revisions table

Revision ID: e4f7a91c2b08
Revises: b3037e7178dc
Create Date: 2026-09-21 13:30:00.000000

Phase 7 Option 1: revisions are independent of ClinicalDocument.
``clinical_document_id`` is nullable and may be set once, from NULL to a
UUID, after doctor approval. Content columns are immutable via trigger.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e4f7a91c2b08"
down_revision: str | None = "b3037e7178dc"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None

_CREATE_TRIGGER_SQL = """
CREATE OR REPLACE FUNCTION protect_document_revision_immutability()
RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'document_revisions is immutable: DELETE is not permitted';
    END IF;

    IF OLD.clinical_document_id IS NOT NULL THEN
        RAISE EXCEPTION 'document_revisions is immutable once linked';
    END IF;

    IF NEW.clinical_document_id IS NULL THEN
        RAISE EXCEPTION 'document_revisions content is immutable';
    END IF;

    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.workflow_id IS DISTINCT FROM OLD.workflow_id
       OR NEW.encounter_id IS DISTINCT FROM OLD.encounter_id
       OR NEW.version_number IS DISTINCT FROM OLD.version_number
       OR NEW.generation_attempt IS DISTINCT FROM OLD.generation_attempt
       OR NEW.content IS DISTINCT FROM OLD.content
       OR NEW.structured_payload IS DISTINCT FROM OLD.structured_payload
       OR NEW.prompt_version IS DISTINCT FROM OLD.prompt_version
       OR NEW.llm_model IS DISTINCT FROM OLD.llm_model
       OR NEW.source_revision_id IS DISTINCT FROM OLD.source_revision_id
       OR NEW.reviewer_feedback IS DISTINCT FROM OLD.reviewer_feedback
       OR NEW.reviewer_id IS DISTINCT FROM OLD.reviewer_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
    THEN
        RAISE EXCEPTION
            'document_revisions is immutable: only clinical_document_id may be set once';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_document_revisions_immutable
BEFORE UPDATE OR DELETE ON document_revisions
FOR EACH ROW EXECUTE FUNCTION protect_document_revision_immutability();
"""

_DROP_TRIGGER_SQL = """
DROP TRIGGER IF EXISTS trg_document_revisions_immutable ON document_revisions;
DROP FUNCTION IF EXISTS protect_document_revision_immutability();
"""


def upgrade() -> None:
    op.create_table(
        "document_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("encounter_id", sa.Uuid(), nullable=False),
        sa.Column("clinical_document_id", sa.Uuid(), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("generation_attempt", sa.Integer(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("structured_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("prompt_version", sa.String(length=100), nullable=True),
        sa.Column("llm_model", sa.String(length=200), nullable=True),
        sa.Column("source_revision_id", sa.Uuid(), nullable=True),
        sa.Column("reviewer_feedback", sa.String(length=2000), nullable=True),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("version_number >= 1", name="ck_document_revisions_version_number_positive"),
        sa.CheckConstraint(
            "generation_attempt >= 0", name="ck_document_revisions_generation_attempt_nonnegative"
        ),
        sa.ForeignKeyConstraint(
            ["clinical_document_id"],
            ["clinical_documents.id"],
            name=op.f("fk_document_revisions_clinical_document_id_clinical_documents"),
        ),
        sa.ForeignKeyConstraint(
            ["encounter_id"],
            ["encounters.id"],
            name=op.f("fk_document_revisions_encounter_id_encounters"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name=op.f("fk_document_revisions_reviewer_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["source_revision_id"],
            ["document_revisions.id"],
            name=op.f("fk_document_revisions_source_revision_id_document_revisions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_revisions")),
        sa.UniqueConstraint(
            "clinical_document_id",
            name=op.f("uq_document_revisions_clinical_document_id"),
        ),
        sa.UniqueConstraint(
            "workflow_id",
            "version_number",
            name="uq_document_revisions_workflow_id_version_number",
        ),
        sa.UniqueConstraint(
            "workflow_id",
            "generation_attempt",
            name="uq_document_revisions_workflow_id_generation_attempt",
        ),
    )
    op.create_index("ix_document_revisions_workflow_id", "document_revisions", ["workflow_id"])
    op.create_index("ix_document_revisions_encounter_id", "document_revisions", ["encounter_id"])
    op.execute(_CREATE_TRIGGER_SQL)


def downgrade() -> None:
    op.execute(_DROP_TRIGGER_SQL)
    op.drop_index("ix_document_revisions_encounter_id", table_name="document_revisions")
    op.drop_index("ix_document_revisions_workflow_id", table_name="document_revisions")
    op.drop_table("document_revisions")

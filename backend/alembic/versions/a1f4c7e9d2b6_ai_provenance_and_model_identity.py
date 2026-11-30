"""AI provenance on every artefact; model identity on index generations (AUD-051)

Revision ID: a1f4c7e9d2b6
Revises: f3d6b8e2a915
Create Date: 2026-11-28 01:30:00.000000

Additive only. Draft revisions and pre-visit summaries record the provider
and the SHA-256 of the prompt template (system text + output schema) next to
the prompt version and model; the revision immutability trigger covers the
new columns. Knowledge index generations record the embedding model that
wrote them, so retrieval can refuse a mismatched model.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1f4c7e9d2b6"
down_revision: str | None = "f3d6b8e2a915"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None

_FUNCTION_WITH_PROVENANCE = """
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
       OR NEW.llm_provider IS DISTINCT FROM OLD.llm_provider
       OR NEW.prompt_sha256 IS DISTINCT FROM OLD.prompt_sha256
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
"""

_FUNCTION_BEFORE = _FUNCTION_WITH_PROVENANCE.replace(
    "       OR NEW.llm_provider IS DISTINCT FROM OLD.llm_provider\n"
    "       OR NEW.prompt_sha256 IS DISTINCT FROM OLD.prompt_sha256\n",
    "",
)


def upgrade() -> None:
    op.add_column("document_revisions", sa.Column("llm_provider", sa.String(64), nullable=True))
    op.add_column("document_revisions", sa.Column("prompt_sha256", sa.String(64), nullable=True))
    op.add_column("pre_visit_summaries", sa.Column("llm_provider", sa.String(64), nullable=True))
    op.add_column("pre_visit_summaries", sa.Column("llm_model", sa.String(200), nullable=True))
    op.add_column("pre_visit_summaries", sa.Column("prompt_sha256", sa.String(64), nullable=True))
    op.add_column(
        "knowledge_index_generations", sa.Column("embedding_model", sa.String(200), nullable=True)
    )
    op.add_column(
        "knowledge_index_generations", sa.Column("embedding_dimension", sa.Integer(), nullable=True)
    )
    op.execute(_FUNCTION_WITH_PROVENANCE)


def downgrade() -> None:
    op.execute(_FUNCTION_BEFORE)
    op.drop_column("knowledge_index_generations", "embedding_dimension")
    op.drop_column("knowledge_index_generations", "embedding_model")
    op.drop_column("pre_visit_summaries", "prompt_sha256")
    op.drop_column("pre_visit_summaries", "llm_model")
    op.drop_column("pre_visit_summaries", "llm_provider")
    op.drop_column("document_revisions", "prompt_sha256")
    op.drop_column("document_revisions", "llm_provider")

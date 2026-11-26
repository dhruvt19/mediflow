"""create knowledge_generations table

Revision ID: 6b2d8f4a1c70
Revises: 5a1f8c3b7d29
Create Date: 2026-11-26 00:00:00.000000

Stage 3, finding A02. The authoritative publication record for knowledge-index
snapshots: exactly one row may be ``active`` (partial unique index), and
retrieval reads only that generation from both Qdrant and Elasticsearch. See
``app.models.knowledge_generation`` and
``docs/stage-3/KNOWLEDGE_GENERATION_LIFECYCLE.md``.

Additive only: no existing table or row is changed. Existing index data has no
generation and stays invisible until the first generation is published with
``python -m app.rag.cli ingest``.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6b2d8f4a1c70"
down_revision: str | None = "5a1f8c3b7d29"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None

_STATES = ("staging", "validated", "active", "retired", "abandoned", "purged")


def upgrade() -> None:
    op.create_table(
        "knowledge_generations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "state",
            sa.Enum(
                *_STATES,
                name="knowledge_generation_state",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("base_generation_id", sa.Uuid(), nullable=True),
        sa.Column("corpus_version", sa.String(length=50), nullable=False),
        sa.Column("embedding_model", sa.String(length=255), nullable=False),
        sa.Column("embedding_dimension", sa.Integer(), nullable=False),
        sa.Column("document_count", sa.Integer(), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("failure_reason", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("abandoned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("document_count >= 0", name="document_count_nonnegative"),
        sa.CheckConstraint("chunk_count >= 0", name="chunk_count_nonnegative"),
        sa.CheckConstraint("embedding_dimension > 0", name="embedding_dimension_positive"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_generations")),
    )
    op.create_index(
        "uq_knowledge_generations_single_active",
        "knowledge_generations",
        ["state"],
        unique=True,
        postgresql_where=sa.text("state = 'active'"),
    )
    op.create_index(
        "ix_knowledge_generations_state_created_at",
        "knowledge_generations",
        ["state", "created_at"],
    )
    op.create_index(
        op.f("ix_knowledge_generations_manifest_sha256"),
        "knowledge_generations",
        ["manifest_sha256"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_knowledge_generations_manifest_sha256"), table_name="knowledge_generations"
    )
    op.drop_index("ix_knowledge_generations_state_created_at", table_name="knowledge_generations")
    op.drop_index("uq_knowledge_generations_single_active", table_name="knowledge_generations")
    op.drop_table("knowledge_generations")

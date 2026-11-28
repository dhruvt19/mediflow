"""knowledge index generations: atomic re-ingestion switch (AUD-021)

Revision ID: f3d6b8e2a915
Revises: e8c2a5d917f4
Create Date: 2026-11-27 22:20:00.000000

One row per knowledge-base ingestion generation. Exactly one may be
``active`` (partial unique index); retrieval filters on it, so switching the
live knowledge base is a single-row update in one transaction. Until the
first generation is activated retrieval is unfiltered, which keeps chunks
ingested before this migration serving.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3d6b8e2a915"
down_revision: str | None = "e8c2a5d917f4"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        "knowledge_index_generations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("generation", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "building",
                "active",
                "retired",
                "failed",
                name="knowledge_generation_status",
                native_enum=False,
                length=16,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("corpus_version", sa.String(length=64), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_index_generations")),
        sa.UniqueConstraint("generation", name=op.f("uq_knowledge_index_generations_generation")),
    )
    op.create_index(
        "uq_knowledge_index_generations_single_active",
        "knowledge_index_generations",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_knowledge_index_generations_single_active", table_name="knowledge_index_generations"
    )
    op.drop_table("knowledge_index_generations")

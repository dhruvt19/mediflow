"""create idempotency_keys table

Revision ID: b3037e7178dc
Revises: 27a2751926f7
Create Date: 2026-09-04 00:16:00.000000

The UNIQUE constraint on (idempotency_key, endpoint) is the actual
concurrency guarantee behind Phase 2 idempotency (Section 18) — see
``app.services.idempotency_service``.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'b3037e7178dc'
down_revision: str | None = '27a2751926f7'
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        'idempotency_keys',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('idempotency_key', sa.String(length=255), nullable=False),
        sa.Column('endpoint', sa.String(length=255), nullable=False),
        sa.Column('request_fingerprint', sa.String(length=64), nullable=False),
        sa.Column('response_status_code', sa.Integer(), nullable=True),
        sa.Column('response_body', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_idempotency_keys')),
        sa.UniqueConstraint(
            'idempotency_key', 'endpoint', name='uq_idempotency_keys_key_endpoint'
        ),
    )


def downgrade() -> None:
    op.drop_table('idempotency_keys')

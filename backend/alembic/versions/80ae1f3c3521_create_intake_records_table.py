"""create intake_records table

Revision ID: 80ae1f3c3521
Revises: 05f428eb011a
Create Date: 2026-09-04 00:12:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '80ae1f3c3521'
down_revision: str | None = '05f428eb011a'
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        'intake_records',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('encounter_id', sa.Uuid(), nullable=False),
        sa.Column('structured_fields', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            'validation_status',
            sa.Enum(
                'complete', 'incomplete',
                name='intake_validation_status', native_enum=False, create_constraint=True, length=20,
            ),
            nullable=False,
        ),
        sa.Column('recorded_by_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(
            ['encounter_id'], ['encounters.id'], name=op.f('fk_intake_records_encounter_id_encounters')
        ),
        sa.ForeignKeyConstraint(
            ['recorded_by_id'], ['users.id'], name=op.f('fk_intake_records_recorded_by_id_users')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_intake_records')),
    )
    op.create_index(
        op.f('ix_intake_records_encounter_id'), 'intake_records', ['encounter_id'], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_intake_records_encounter_id'), table_name='intake_records')
    op.drop_table('intake_records')

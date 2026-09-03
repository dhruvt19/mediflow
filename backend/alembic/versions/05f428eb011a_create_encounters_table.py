"""create encounters table

Revision ID: 05f428eb011a
Revises: ede1e2f1315a
Create Date: 2026-09-04 00:11:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '05f428eb011a'
down_revision: str | None = 'ede1e2f1315a'
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        'encounters',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('patient_id', sa.Uuid(), nullable=False),
        sa.Column('assigned_doctor_id', sa.Uuid(), nullable=False),
        sa.Column('created_by_id', sa.Uuid(), nullable=False),
        sa.Column(
            'status',
            sa.Enum(
                'scheduled', 'in_progress', 'completed', 'cancelled',
                name='encounter_status', native_enum=False, create_constraint=True, length=20,
            ),
            nullable=False,
        ),
        sa.Column('reason', sa.String(length=1000), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(
            ['assigned_doctor_id'], ['users.id'], name=op.f('fk_encounters_assigned_doctor_id_users')
        ),
        sa.ForeignKeyConstraint(
            ['created_by_id'], ['users.id'], name=op.f('fk_encounters_created_by_id_users')
        ),
        sa.ForeignKeyConstraint(
            ['patient_id'], ['patients.id'], name=op.f('fk_encounters_patient_id_patients')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_encounters')),
    )
    op.create_index(
        op.f('ix_encounters_assigned_doctor_id'), 'encounters', ['assigned_doctor_id'], unique=False
    )
    op.create_index(op.f('ix_encounters_patient_id'), 'encounters', ['patient_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_encounters_patient_id'), table_name='encounters')
    op.drop_index(op.f('ix_encounters_assigned_doctor_id'), table_name='encounters')
    op.drop_table('encounters')

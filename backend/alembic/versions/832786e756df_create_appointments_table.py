"""create appointments table

Revision ID: 832786e756df
Revises: c216a8f0e74d
Create Date: 2026-09-04 00:14:00.000000

Enables the ``btree_gist`` extension, which provides the GiST equality
operator class for ``uuid`` that the ``EXCLUDE USING gist`` constraint on
``doctor_id`` needs. This is the DB-level, race-safe guarantee against
double-booking a doctor (Phase 2 spec Section 13) — see
``app.models.appointment`` for the corresponding SQLAlchemy declaration.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '832786e756df'
down_revision: str | None = 'c216a8f0e74d'
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS btree_gist')

    op.create_table(
        'appointments',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('patient_id', sa.Uuid(), nullable=False),
        sa.Column('doctor_id', sa.Uuid(), nullable=False),
        sa.Column('encounter_id', sa.Uuid(), nullable=True),
        sa.Column('scheduled_start', sa.DateTime(timezone=True), nullable=False),
        sa.Column('scheduled_end', sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            'status',
            sa.Enum(
                'scheduled', 'completed', 'cancelled',
                name='appointment_status', native_enum=False, create_constraint=True, length=20,
            ),
            nullable=False,
        ),
        sa.Column('reason', sa.String(length=1000), nullable=False),
        sa.Column('created_by_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        postgresql.ExcludeConstraint(
            (sa.text('doctor_id'), '='),
            (sa.text('tstzrange(scheduled_start, scheduled_end)'), '&&'),
            where=sa.text("status = 'scheduled'"),
            using='gist',
            name='ex_appointments_doctor_time_overlap',
        ),
        sa.ForeignKeyConstraint(
            ['created_by_id'], ['users.id'], name=op.f('fk_appointments_created_by_id_users')
        ),
        sa.ForeignKeyConstraint(
            ['doctor_id'], ['users.id'], name=op.f('fk_appointments_doctor_id_users')
        ),
        sa.ForeignKeyConstraint(
            ['encounter_id'], ['encounters.id'], name=op.f('fk_appointments_encounter_id_encounters')
        ),
        sa.ForeignKeyConstraint(
            ['patient_id'], ['patients.id'], name=op.f('fk_appointments_patient_id_patients')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_appointments')),
    )
    op.create_index(op.f('ix_appointments_doctor_id'), 'appointments', ['doctor_id'], unique=False)
    op.create_index(op.f('ix_appointments_patient_id'), 'appointments', ['patient_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_appointments_patient_id'), table_name='appointments')
    op.drop_index(op.f('ix_appointments_doctor_id'), table_name='appointments')
    op.drop_table('appointments')
    # Deliberately not dropping the btree_gist extension on downgrade: it
    # is a shared, harmless, idempotent-to-create database-level extension
    # that other objects may come to rely on; dropping it is unnecessary
    # for a clean downgrade of this table.

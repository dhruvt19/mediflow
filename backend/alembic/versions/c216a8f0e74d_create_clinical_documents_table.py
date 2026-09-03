"""create clinical_documents table

Revision ID: c216a8f0e74d
Revises: 80ae1f3c3521
Create Date: 2026-09-04 00:13:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c216a8f0e74d'
down_revision: str | None = '80ae1f3c3521'
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        'clinical_documents',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('encounter_id', sa.Uuid(), nullable=False),
        sa.Column(
            'document_type',
            sa.Enum(
                'soap_note', 'consultation_summary', 'referral_letter',
                name='clinical_document_type', native_enum=False, create_constraint=True, length=30,
            ),
            nullable=False,
        ),
        sa.Column(
            'status',
            sa.Enum(
                'drafted', 'pending_review', 'finalized', 'rejected',
                name='clinical_document_status', native_enum=False, create_constraint=True, length=20,
            ),
            nullable=False,
        ),
        sa.Column('content', sa.String(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('rejection_reason', sa.String(length=2000), nullable=True),
        sa.Column('authored_by_id', sa.Uuid(), nullable=False),
        sa.Column('reviewed_by_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(
            ['authored_by_id'], ['users.id'], name=op.f('fk_clinical_documents_authored_by_id_users')
        ),
        sa.ForeignKeyConstraint(
            ['encounter_id'], ['encounters.id'], name=op.f('fk_clinical_documents_encounter_id_encounters')
        ),
        sa.ForeignKeyConstraint(
            ['reviewed_by_id'], ['users.id'], name=op.f('fk_clinical_documents_reviewed_by_id_users')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_clinical_documents')),
    )
    op.create_index(
        op.f('ix_clinical_documents_encounter_id'), 'clinical_documents', ['encounter_id'], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_clinical_documents_encounter_id'), table_name='clinical_documents')
    op.drop_table('clinical_documents')

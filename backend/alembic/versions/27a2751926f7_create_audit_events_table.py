"""create audit_events table

Revision ID: 27a2751926f7
Revises: 832786e756df
Create Date: 2026-09-04 00:15:00.000000

Adds a DB-level trigger that rejects any UPDATE/DELETE against
``audit_events`` (confirmed Phase 2 decision, Section 14). This is
enforced regardless of which DB role performs the mutation — including the
application's own connection/table owner, which is why a trigger is used
here rather than a plain ``REVOKE`` (a `REVOKE` does not bind the table
owner). Scope note: this does not stop a Postgres superuser from disabling
the trigger first (``ALTER TABLE ... DISABLE TRIGGER ...``); full
protection against that would require DB-role separation, which is
out of scope for Phase 2 (see README).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '27a2751926f7'
down_revision: str | None = '832786e756df'
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None

_CREATE_TRIGGER_SQL = """
CREATE OR REPLACE FUNCTION prevent_audit_event_mutation()
RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only: % is not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_audit_events_immutable
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW EXECUTE FUNCTION prevent_audit_event_mutation();
"""

_DROP_TRIGGER_SQL = """
DROP TRIGGER IF EXISTS trg_audit_events_immutable ON audit_events;
DROP FUNCTION IF EXISTS prevent_audit_event_mutation();
"""


def upgrade() -> None:
    op.create_table(
        'audit_events',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('actor_id', sa.Uuid(), nullable=True),
        sa.Column('action', sa.String(length=100), nullable=False),
        sa.Column('entity_type', sa.String(length=50), nullable=False),
        sa.Column('entity_id', sa.Uuid(), nullable=False),
        sa.Column(
            'outcome',
            sa.Enum(
                'success', 'failure',
                name='audit_outcome', native_enum=False, create_constraint=True, length=20,
            ),
            nullable=False,
        ),
        sa.Column('event_metadata', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(
            ['actor_id'], ['users.id'], name=op.f('fk_audit_events_actor_id_users')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_events')),
    )
    op.create_index(op.f('ix_audit_events_action'), 'audit_events', ['action'], unique=False)
    op.create_index(op.f('ix_audit_events_created_at'), 'audit_events', ['created_at'], unique=False)
    op.create_index(op.f('ix_audit_events_entity_id'), 'audit_events', ['entity_id'], unique=False)
    op.create_index(op.f('ix_audit_events_entity_type'), 'audit_events', ['entity_type'], unique=False)

    op.execute(_CREATE_TRIGGER_SQL)


def downgrade() -> None:
    op.execute(_DROP_TRIGGER_SQL)

    op.drop_index(op.f('ix_audit_events_entity_type'), table_name='audit_events')
    op.drop_index(op.f('ix_audit_events_entity_id'), table_name='audit_events')
    op.drop_index(op.f('ix_audit_events_created_at'), table_name='audit_events')
    op.drop_index(op.f('ix_audit_events_action'), table_name='audit_events')
    op.drop_table('audit_events')

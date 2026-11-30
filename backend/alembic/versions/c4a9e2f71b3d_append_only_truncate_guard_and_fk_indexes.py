"""database hardening: TRUNCATE guard on append-only tables, FK indexes (AUD-039)

Revision ID: c4a9e2f71b3d
Revises: b7e2c9d4a1f0
Create Date: 2026-11-27 20:30:00.000000

1. **TRUNCATE guard.** The append-only tables already refused row-level UPDATE
   and DELETE, but ``TRUNCATE`` is a statement-level operation that row
   triggers never see, so ``TRUNCATE audit_events`` silently erased the audit
   trail. A ``BEFORE TRUNCATE ... FOR EACH STATEMENT`` trigger now refuses it
   on every append-only table. (The least-privilege application role created by
   ``python -m app.db.provision_roles`` additionally has no TRUNCATE privilege
   at all; the trigger also protects against the owner role.)
2. **Foreign-key indexes.** 27 foreign keys had no index on the referencing
   column, so every delete/update of a referenced row (and every "rows by this
   user/visit" query) scanned the whole child table. Indexes are built with
   ``CREATE INDEX CONCURRENTLY`` so a production upgrade never blocks writes;
   ``IF NOT EXISTS`` keeps a retried upgrade idempotent.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4a9e2f71b3d"
down_revision: str | None = "b7e2c9d4a1f0"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None

APPEND_ONLY_TABLES: tuple[str, ...] = (
    "audit_events",
    "document_revisions",
    "pre_visit_summaries",
    "proposal_decisions",
)

#: (table, column) for every foreign key that had no covering index.
FK_INDEXES: tuple[tuple[str, str], ...] = (
    ("appointments", "created_by_id"),
    ("appointments", "encounter_id"),
    ("audit_events", "actor_id"),
    ("clinical_documents", "authored_by_id"),
    ("clinical_documents", "reviewed_by_id"),
    ("clinical_proposals", "created_by_id"),
    ("communication_drafts", "created_by_id"),
    ("counselling_sessions", "counsellor_id"),
    ("counselling_sessions", "encounter_id"),
    ("counselling_sessions", "recorded_by_id"),
    ("document_revisions", "reviewer_id"),
    ("document_revisions", "source_revision_id"),
    ("encounters", "created_by_id"),
    ("intake_records", "recorded_by_id"),
    ("invoices", "created_by_id"),
    ("invoices", "encounter_id"),
    ("medication_records", "created_by_id"),
    ("medication_records", "encounter_id"),
    ("medication_records", "prescribed_by_id"),
    ("patient_files", "encounter_id"),
    ("patient_files", "uploaded_by_id"),
    ("patient_intake_sessions", "created_by_id"),
    ("patient_tasks", "created_by_id"),
    ("patients", "created_by_id"),
    ("payments", "recorded_by_id"),
    ("pre_visit_summaries", "created_by_id"),
    ("workflow_action_executions", "created_by_id"),
)

_TRUNCATE_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION prevent_append_only_truncate()
RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: TRUNCATE is not permitted', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;
"""


def _index_name(table: str, column: str) -> str:
    # Matches the metadata naming convention "ix_%(column_0_label)s".
    return f"ix_{table}_{column}"


def upgrade() -> None:
    op.execute(_TRUNCATE_GUARD_FUNCTION)
    for table in APPEND_ONLY_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_truncate ON {table}")
        op.execute(
            f"CREATE TRIGGER trg_{table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION prevent_append_only_truncate()"
        )

    # CONCURRENTLY cannot run inside a transaction block.
    with op.get_context().autocommit_block():
        for table, column in FK_INDEXES:
            op.create_index(
                op.f(_index_name(table, column)),
                table,
                [column],
                postgresql_concurrently=True,
                if_not_exists=True,
            )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for table, column in reversed(FK_INDEXES):
            op.drop_index(
                op.f(_index_name(table, column)),
                table_name=table,
                postgresql_concurrently=True,
                if_exists=True,
            )
    for table in APPEND_ONLY_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_truncate ON {table}")
    op.execute("DROP FUNCTION IF EXISTS prevent_append_only_truncate()")

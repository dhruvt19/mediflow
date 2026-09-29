"""Phase 11C-2: clinical proposals and their immutable decision history.

Two additive tables:

* ``clinical_proposals`` - the current projection of one workflow proposal;
* ``proposal_decisions`` - append-only history of clinician decisions.

Purely additive: no existing table, column, constraint or row is touched.

Foreign keys use the repository's established policy (no ``ON DELETE``, i.e.
PostgreSQL ``NO ACTION``), so a proposal with decisions cannot be deleted out
from under its own history and a patient/encounter with proposals cannot be
deleted either. This matches how ``audit_events`` already behaves.

The append-only trigger on ``proposal_decisions`` is duplicated - not shared -
with the SQLAlchemy ``after_create`` DDL on the model, for the reason
documented on ``AuditEvent``: the test suite builds its schema with
``Base.metadata.create_all``, so both paths must install the invariant.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e1a2b3c4d51c"
down_revision: str | None = "d9e1f4b6c31c"
branch_labels: str | None = None
depends_on: str | None = None

_APPEND_ONLY_TRIGGER = """
CREATE OR REPLACE FUNCTION prevent_proposal_decision_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'proposal_decisions is append-only: % is not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_proposal_decisions_immutable ON proposal_decisions;

CREATE TRIGGER trg_proposal_decisions_immutable
    BEFORE UPDATE OR DELETE ON proposal_decisions
    FOR EACH ROW EXECUTE FUNCTION prevent_proposal_decision_mutation();
"""

_DROP_TRIGGER = """
DROP TRIGGER IF EXISTS trg_proposal_decisions_immutable ON proposal_decisions;
DROP FUNCTION IF EXISTS prevent_proposal_decision_mutation();
"""


def upgrade() -> None:
    op.create_table(
        "clinical_proposals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "patient_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("patients.id"),
            nullable=False,
        ),
        sa.Column(
            "encounter_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("encounters.id"),
            nullable=True,
        ),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=1000), nullable=False),
        sa.Column("rationale", sa.String(length=2000), nullable=False, server_default=""),
        sa.Column("grounding_verdict", sa.String(length=32), nullable=False),
        sa.Column("grounding_reason", sa.String(length=32), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("evidence_refs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("conflicts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("information_gaps", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("proposer", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("version >= 1", name="clinical_proposal_version_positive"),
        sa.CheckConstraint(
            "status IN ('proposed','accepted','modified','rejected')",
            name="clinical_proposal_status",
        ),
        sa.CheckConstraint(
            "kind IN ('review_medication_list','confirm_missing_information',"
            "'reconcile_conflicting_records','confirm_during_visit','other_workflow_review')",
            name="clinical_proposal_kind",
        ),
        sa.CheckConstraint(
            "grounding_verdict IN ('supported','contradicted','unverifiable','unsupported')",
            name="clinical_proposal_grounding_verdict",
        ),
    )
    op.create_index("ix_clinical_proposals_patient_id", "clinical_proposals", ["patient_id"])
    op.create_index("ix_clinical_proposals_encounter_id", "clinical_proposals", ["encounter_id"])
    op.create_index(
        "ix_clinical_proposals_correlation_id", "clinical_proposals", ["correlation_id"]
    )

    op.create_table(
        "proposal_decisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "proposal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("clinical_proposals.id"),
            nullable=False,
        ),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("decision_reason", sa.String(length=2000), nullable=True),
        sa.Column("modification", sa.String(length=1000), nullable=True),
        sa.Column("proposal_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "decided_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("proposal_version >= 1", name="proposal_decision_version_positive"),
        sa.CheckConstraint(
            "decision IN ('accepted','modified','rejected')", name="proposal_decision_value"
        ),
        sa.CheckConstraint(
            "decision <> 'rejected' OR (decision_reason IS NOT NULL "
            "AND btrim(decision_reason) <> '')",
            name="proposal_decision_rejection_reason_required",
        ),
        sa.CheckConstraint(
            "(decision = 'modified') = (modification IS NOT NULL)",
            name="proposal_decision_modification_matches_decision",
        ),
    )
    op.create_index("ix_proposal_decisions_proposal_id", "proposal_decisions", ["proposal_id"])
    op.create_index("ix_proposal_decisions_decided_by", "proposal_decisions", ["decided_by"])
    op.create_index(
        "ix_proposal_decisions_correlation_id", "proposal_decisions", ["correlation_id"]
    )
    op.execute(_APPEND_ONLY_TRIGGER)


def downgrade() -> None:
    op.execute(_DROP_TRIGGER)
    op.drop_index("ix_proposal_decisions_correlation_id", table_name="proposal_decisions")
    op.drop_index("ix_proposal_decisions_decided_by", table_name="proposal_decisions")
    op.drop_index("ix_proposal_decisions_proposal_id", table_name="proposal_decisions")
    op.drop_table("proposal_decisions")
    op.drop_index("ix_clinical_proposals_correlation_id", table_name="clinical_proposals")
    op.drop_index("ix_clinical_proposals_encounter_id", table_name="clinical_proposals")
    op.drop_index("ix_clinical_proposals_patient_id", table_name="clinical_proposals")
    op.drop_table("clinical_proposals")

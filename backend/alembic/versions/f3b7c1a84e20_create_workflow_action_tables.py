"""create workflow action tables

Revision ID: f3b7c1a84e20
Revises: e4f7a91c2b08
Create Date: 2026-09-22 14:40:00.000000

Phase 8: durable action executions, patient tasks, and communication
drafts. Appointments gain a nullable unique link back to the execution
that created them. Existing appointment rows stay valid (the column is
null). The logical-action unique constraint is the idempotency invariant.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f3b7c1a84e20"
down_revision: str | None = "e4f7a91c2b08"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        "workflow_action_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("encounter_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column(
            "action_type",
            sa.Enum(
                "create_follow_up_appointment",
                "create_patient_task",
                "generate_patient_communication_draft",
                name="workflow_action_type",
                native_enum=False,
                create_constraint=True,
                length=64,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "running",
                "succeeded",
                "failed",
                name="workflow_action_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column(
            "input_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "result_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["encounter_id"],
            ["encounters.id"],
            name=op.f("fk_workflow_action_executions_encounter_id_encounters"),
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_workflow_action_executions_patient_id_patients"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_workflow_action_executions_created_by_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_action_executions")),
        sa.UniqueConstraint(
            "workflow_id",
            "action_type",
            "idempotency_key",
            name="uq_workflow_action_executions_logical_action",
        ),
    )
    op.create_index(
        op.f("ix_workflow_action_executions_workflow_id"),
        "workflow_action_executions",
        ["workflow_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_action_executions_encounter_id"),
        "workflow_action_executions",
        ["encounter_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_action_executions_patient_id"),
        "workflow_action_executions",
        ["patient_id"],
        unique=False,
    )

    op.create_table(
        "patient_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("encounter_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("action_execution_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=4000), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "completed",
                "cancelled",
                name="patient_task_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patients.id"], name=op.f("fk_patient_tasks_patient_id_patients")
        ),
        sa.ForeignKeyConstraint(
            ["encounter_id"],
            ["encounters.id"],
            name=op.f("fk_patient_tasks_encounter_id_encounters"),
        ),
        sa.ForeignKeyConstraint(
            ["action_execution_id"],
            ["workflow_action_executions.id"],
            name="fk_patient_tasks_action_execution_id",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_patient_tasks_created_by_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_tasks")),
        sa.UniqueConstraint(
            "action_execution_id", name=op.f("uq_patient_tasks_action_execution_id")
        ),
    )
    op.create_index(
        op.f("ix_patient_tasks_patient_id"), "patient_tasks", ["patient_id"], unique=False
    )
    op.create_index(
        op.f("ix_patient_tasks_encounter_id"), "patient_tasks", ["encounter_id"], unique=False
    )
    op.create_index(
        op.f("ix_patient_tasks_workflow_id"), "patient_tasks", ["workflow_id"], unique=False
    )

    op.create_table(
        "communication_drafts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("encounter_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("action_execution_id", sa.Uuid(), nullable=False),
        sa.Column(
            "communication_type",
            sa.Enum(
                "patient_message",
                "follow_up_summary",
                "care_instruction",
                name="communication_draft_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.String(length=8000), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "draft",
                name="communication_draft_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_communication_drafts_patient_id_patients"),
        ),
        sa.ForeignKeyConstraint(
            ["encounter_id"],
            ["encounters.id"],
            name=op.f("fk_communication_drafts_encounter_id_encounters"),
        ),
        sa.ForeignKeyConstraint(
            ["action_execution_id"],
            ["workflow_action_executions.id"],
            name="fk_communication_drafts_action_execution_id",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_communication_drafts_created_by_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_communication_drafts")),
        sa.UniqueConstraint(
            "action_execution_id",
            name=op.f("uq_communication_drafts_action_execution_id"),
        ),
    )
    op.create_index(
        op.f("ix_communication_drafts_patient_id"),
        "communication_drafts",
        ["patient_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_communication_drafts_encounter_id"),
        "communication_drafts",
        ["encounter_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_communication_drafts_workflow_id"),
        "communication_drafts",
        ["workflow_id"],
        unique=False,
    )

    op.add_column(
        "appointments",
        sa.Column("action_execution_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_appointments_action_execution_id",
        "appointments",
        "workflow_action_executions",
        ["action_execution_id"],
        ["id"],
    )
    op.create_unique_constraint(
        op.f("uq_appointments_action_execution_id"),
        "appointments",
        ["action_execution_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("uq_appointments_action_execution_id"), "appointments", type_="unique"
    )
    op.drop_constraint(
        "fk_appointments_action_execution_id",
        "appointments",
        type_="foreignkey",
    )
    op.drop_column("appointments", "action_execution_id")

    op.drop_index(op.f("ix_communication_drafts_workflow_id"), table_name="communication_drafts")
    op.drop_index(op.f("ix_communication_drafts_encounter_id"), table_name="communication_drafts")
    op.drop_index(op.f("ix_communication_drafts_patient_id"), table_name="communication_drafts")
    op.drop_table("communication_drafts")

    op.drop_index(op.f("ix_patient_tasks_workflow_id"), table_name="patient_tasks")
    op.drop_index(op.f("ix_patient_tasks_encounter_id"), table_name="patient_tasks")
    op.drop_index(op.f("ix_patient_tasks_patient_id"), table_name="patient_tasks")
    op.drop_table("patient_tasks")

    op.drop_index(
        op.f("ix_workflow_action_executions_patient_id"),
        table_name="workflow_action_executions",
    )
    op.drop_index(
        op.f("ix_workflow_action_executions_encounter_id"),
        table_name="workflow_action_executions",
    )
    op.drop_index(
        op.f("ix_workflow_action_executions_workflow_id"),
        table_name="workflow_action_executions",
    )
    op.drop_table("workflow_action_executions")

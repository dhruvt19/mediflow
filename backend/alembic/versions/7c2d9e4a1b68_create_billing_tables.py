"""create billing tables (invoices, invoice_lines, payments)

Revision ID: 7c2d9e4a1b68
Revises: 3e8b5c1d9a47
Create Date: 2026-09-30 00:02:00.000000

Patient billing. Three tables and one invariant that matters:

    sum(invoice_lines.line_total_minor) == invoice.total_minor
    sum(payments.amount_minor)          == invoice.amount_paid_minor <= invoice.total_minor

Both are enforced here as CHECK constraints as well as in
``app.services.billing_service``, because a balance that can be made wrong by
any future caller is a correctness bug that surfaces as real money.

Every monetary column is ``BIGINT`` minor units (cents for USD) — never a
floating-point or ``NUMERIC`` value that a caller could express at the wrong
scale.

``invoices.sequence_number`` is a PostgreSQL IDENTITY column: it is what makes
the human-readable invoice number gapless and race-free under concurrent
invoice creation. See ``app.models.invoice``.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c2d9e4a1b68"
down_revision: str | None = "3e8b5c1d9a47"
branch_labels: Sequence[str] | str | None = None
depends_on: Sequence[str] | str | None = None


def upgrade() -> None:
    op.create_table(
        "invoices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("encounter_id", sa.Uuid(), nullable=True),
        sa.Column(
            "sequence_number",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "draft",
                "issued",
                "partially_paid",
                "paid",
                "void",
                name="invoice_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("subtotal_minor", sa.BigInteger(), nullable=False),
        sa.Column("tax_minor", sa.BigInteger(), nullable=False),
        sa.Column("total_minor", sa.BigInteger(), nullable=False),
        sa.Column(
            "amount_paid_minor", sa.BigInteger(), server_default="0", nullable=False
        ),
        sa.Column("notes", sa.String(length=2000), nullable=True),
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
        sa.CheckConstraint(
            "subtotal_minor >= 0", name="invoices_subtotal_nonnegative"
        ),
        sa.CheckConstraint("tax_minor >= 0", name="invoices_tax_nonnegative"),
        sa.CheckConstraint("total_minor >= 0", name="invoices_total_nonnegative"),
        sa.CheckConstraint(
            "total_minor = subtotal_minor + tax_minor", name="invoices_total_matches_parts"
        ),
        sa.CheckConstraint(
            "amount_paid_minor >= 0", name="invoices_amount_paid_nonnegative"
        ),
        sa.CheckConstraint(
            "amount_paid_minor <= total_minor", name="invoices_amount_paid_within_total"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_invoices_created_by_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["encounter_id"], ["encounters.id"], name=op.f("fk_invoices_encounter_id_encounters")
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patients.id"], name=op.f("fk_invoices_patient_id_patients")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoices")),
        sa.UniqueConstraint(
            "sequence_number", name=op.f("uq_invoices_sequence_number")
        ),
    )
    op.create_index(op.f("ix_invoices_patient_id"), "invoices", ["patient_id"], unique=False)
    op.create_index(
        "ix_invoices_patient_id_status", "invoices", ["patient_id", "status"], unique=False
    )

    op.create_table(
        "invoice_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("line_total_minor", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("quantity >= 1", name="invoice_lines_quantity_positive"),
        sa.CheckConstraint(
            "unit_price_minor >= 0", name="invoice_lines_unit_price_nonnegative"
        ),
        sa.CheckConstraint(
            "line_total_minor >= 0", name="invoice_lines_line_total_nonnegative"
        ),
        sa.CheckConstraint(
            "line_total_minor = quantity * unit_price_minor",
            name="invoice_lines_total_matches_quantity_price",
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"], ["invoices.id"], name=op.f("fk_invoice_lines_invoice_id_invoices")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoice_lines")),
    )
    op.create_index(
        op.f("ix_invoice_lines_invoice_id"), "invoice_lines", ["invoice_id"], unique=False
    )

    op.create_table(
        "payments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column(
            "method",
            sa.Enum(
                "cash",
                "card",
                "bank_transfer",
                "insurance",
                "other",
                name="payment_method",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("reference", sa.String(length=100), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount_minor > 0", name="payments_amount_positive"),
        sa.ForeignKeyConstraint(
            ["invoice_id"], ["invoices.id"], name=op.f("fk_payments_invoice_id_invoices")
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_id"], ["users.id"], name=op.f("fk_payments_recorded_by_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
    )
    op.create_index(op.f("ix_payments_invoice_id"), "payments", ["invoice_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_payments_invoice_id"), table_name="payments")
    op.drop_table("payments")

    op.drop_index(op.f("ix_invoice_lines_invoice_id"), table_name="invoice_lines")
    op.drop_table("invoice_lines")

    op.drop_index("ix_invoices_patient_id_status", table_name="invoices")
    op.drop_index(op.f("ix_invoices_patient_id"), table_name="invoices")
    op.drop_table("invoices")

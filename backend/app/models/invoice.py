"""Billing persistence models: ``Invoice`` and ``InvoiceLine``.

Money is stored as **integer minor units** (cents for USD) in 64-bit columns,
never as a floating-point number. This is the standard for financial data: a
``float`` cannot represent 0.10 exactly, and rounding drift on a balance is a
correctness bug that surfaces as real money. Every amount in this module is
therefore an exact integer, and every derived total is computed server-side —
the client never sends a total.

The invoice lifecycle is append-only after issuance (see
``app.models.enums.InvoiceStatus``): a correction is a void plus a new invoice,
so the financial trail can be audited rather than rewritten.

``amount_paid_minor`` is a *cached* aggregate of the ``payments`` rows. It is
maintained only by ``BillingService``, under a ``SELECT ... FOR UPDATE`` lock on
this row, so two payments posted concurrently cannot both spend the same
balance. The database backstops that with ``ck_invoices_amount_paid_within_total``
(``amount_paid_minor <= total_minor``), which makes overpayment impossible even
if a future caller bypasses the service.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import InvoiceStatus

_status_type = Enum(
    InvoiceStatus,
    name="invoice_status",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)

#: ISO 4217 alphabetic code. Validated at the API boundary; stored uppercase.
_CURRENCY_LENGTH = 3


class Invoice(Base):
    """One invoice raised against a patient's account."""

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("subtotal_minor >= 0", name="invoices_subtotal_nonnegative"),
        CheckConstraint("tax_minor >= 0", name="invoices_tax_nonnegative"),
        CheckConstraint("total_minor >= 0", name="invoices_total_nonnegative"),
        CheckConstraint(
            "total_minor = subtotal_minor + tax_minor", name="invoices_total_matches_parts"
        ),
        CheckConstraint("amount_paid_minor >= 0", name="invoices_amount_paid_nonnegative"),
        CheckConstraint(
            "amount_paid_minor <= total_minor", name="invoices_amount_paid_within_total"
        ),
        Index("ix_invoices_patient_id_status", "patient_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    #: The encounter the charges arose from, when the invoice is raised for a
    #: specific visit. Null for account-level billing.
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=True, index=True
    )

    #: Monotonic per-database sequence, exposed to clients as the formatted
    #: :attr:`invoice_number`. A sequence (rather than a derived or random
    #: value) is what makes the number gapless and race-free under concurrent
    #: invoice creation.
    sequence_number: Mapped[int] = mapped_column(Integer, Identity(), nullable=False, unique=True)

    status: Mapped[InvoiceStatus] = mapped_column(
        _status_type, nullable=False, default=InvoiceStatus.DRAFT
    )
    #: Set when the invoice moves out of ``draft``. Null until then.
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    #: ISO 4217 alphabetic code (e.g. "USD"). One invoice carries one currency;
    #: MediFlow does not do FX conversion.
    currency: Mapped[str] = mapped_column(String(_CURRENCY_LENGTH), nullable=False, default="USD")

    #: Sum of the line totals. Recomputed server-side from the lines.
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    #: Cached aggregate of the invoice's payments. See the module docstring.
    amount_paid_minor: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )

    notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    @property
    def invoice_number(self) -> str:
        """Human-readable, stable invoice number derived from the sequence.

        Implemented as a property rather than a stored column so the number
        cannot drift from the sequence that produced it.
        """

        return f"INV-{self.sequence_number:06d}"

    @property
    def balance_due_minor(self) -> int:
        """Outstanding amount still owed on this invoice."""

        return self.total_minor - self.amount_paid_minor

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return (
            f"Invoice(id={self.id!r}, invoice_number={self.invoice_number!r}, "
            f"status={self.status!r})"
        )


class InvoiceLine(Base):
    """One chargeable item on an invoice.

    Lines are immutable once the invoice is issued — the service refuses to add
    or edit them afterwards. A line total is always exactly
    ``quantity * unit_price_minor``; that identity is enforced by a database
    check so a drifted total can never reach a report.
    """

    __tablename__ = "invoice_lines"
    __table_args__ = (
        CheckConstraint("quantity >= 1", name="invoice_lines_quantity_positive"),
        CheckConstraint("unit_price_minor >= 0", name="invoice_lines_unit_price_nonnegative"),
        CheckConstraint("line_total_minor >= 0", name="invoice_lines_line_total_nonnegative"),
        CheckConstraint(
            "line_total_minor = quantity * unit_price_minor",
            name="invoice_lines_total_matches_quantity_price",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("invoices.id"), nullable=False, index=True
    )

    #: What was provided. Free text: charge descriptions come from a local
    #: chargemaster MediFlow does not model.
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return (
            f"InvoiceLine(id={self.id!r}, description={self.description!r}, "
            f"line_total_minor={self.line_total_minor!r})"
        )

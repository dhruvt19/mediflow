"""Payment persistence model.

One row is one settlement posted against an invoice. Payments are strictly
append-only: there is no "edit a payment" operation anywhere in the API, and a
mistake is corrected by voiding the invoice and raising a new one, exactly as
invoice corrections are. That keeps the money trail auditable — a balance can
always be re-derived by summing this table.

The invariant that matters is ``sum(invoice.payments) <= invoice.total``. It is
enforced twice, on purpose:

1. ``BillingService.post_payment`` loads the invoice with a ``FOR UPDATE`` row
   lock and re-checks the balance after the lock is granted, so two concurrent
   payments cannot both spend the same remaining balance.
2. ``ck_invoices_amount_paid_within_total`` on the ``invoices`` table rejects an
   over-payment at the database level even if a future caller bypasses (1).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Enum, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import PaymentMethod

_method_type = Enum(
    PaymentMethod,
    name="payment_method",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class Payment(Base):
    """One settlement posted against an invoice."""

    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("amount_minor > 0", name="payments_amount_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("invoices.id"), nullable=False, index=True
    )

    #: Amount settled, in minor units. Always strictly positive; a refund is
    #: not modelled as a negative payment.
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    method: Mapped[PaymentMethod] = mapped_column(_method_type, nullable=False)
    #: External reference as supplied (card receipt id, transfer reference,
    #: insurer remittance id). Kept verbatim; MediFlow never validates it
    #: against a payment processor because it does not talk to one.
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    #: When the money moved, as recorded. Distinct from ``created_at`` (when
    #: the row was written) because payments are frequently posted late.
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    recorded_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return (
            f"Payment(id={self.id!r}, amount_minor={self.amount_minor!r}, "
            f"method={self.method!r})"
        )

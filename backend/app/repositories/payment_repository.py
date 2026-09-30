"""Data-access operations for the ``Payment`` entity.

Payments are append-only: there is no update or delete operation here, and the
API exposes none. A balance is always re-derivable by summing this table, which
is what makes the financial trail auditable.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import PaymentMethod
from app.models.payment import Payment


class PaymentRepository:
    """Repository for ``Payment`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        invoice_id: uuid.UUID,
        amount_minor: int,
        method: PaymentMethod,
        reference: str | None,
        paid_at: datetime,
        recorded_by_id: uuid.UUID,
    ) -> Payment:
        payment = Payment(
            invoice_id=invoice_id,
            amount_minor=amount_minor,
            method=method,
            reference=reference,
            paid_at=paid_at,
            recorded_by_id=recorded_by_id,
        )
        self._session.add(payment)
        self._session.flush()
        self._session.refresh(payment)
        return payment

    def sum_for_invoice(self, invoice_id: uuid.UUID) -> int:
        """Total settled against an invoice, in minor units.

        Reads the payments themselves rather than the invoice's cached
        ``amount_paid_minor``, so the cache can always be checked against the
        rows that produced it.
        """

        statement = select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(
            Payment.invoice_id == invoice_id
        )
        return int(self._session.execute(statement).scalar_one() or 0)

    def list_for_invoice(
        self, invoice_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Payment], int]:
        count_statement = (
            select(func.count()).select_from(Payment).where(Payment.invoice_id == invoice_id)
        )
        total = int(self._session.execute(count_statement).scalar_one())

        statement = (
            select(Payment)
            .where(Payment.invoice_id == invoice_id)
            .order_by(Payment.paid_at.desc(), Payment.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total

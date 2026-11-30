"""Data-access operations for the ``Invoice`` and ``InvoiceLine`` entities.

``get_by_id`` supports ``for_update`` because the billing service must lock the
invoice row before recomputing its balance: two concurrent payments that both
read ``amount_paid_minor`` without the lock could each decide the full balance
was still available (see ``app.models.payment``).
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import InvoiceStatus
from app.models.invoice import Invoice, InvoiceLine


class InvoiceRepository:
    """Repository for ``Invoice`` and ``InvoiceLine`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, invoice_id: uuid.UUID, *, for_update: bool = False) -> Invoice | None:
        statement = select(Invoice).where(Invoice.id == invoice_id)
        if for_update:
            # Must be the statement's last modifier: FOR UPDATE cannot follow a
            # LIMIT/OFFSET in PostgreSQL.
            # populate_existing: once the lock is granted, refresh an instance
            # this session already holds with the row as committed by whoever
            # held the lock before us, instead of keeping stale attributes.
            statement = statement.with_for_update().execution_options(populate_existing=True)
        return self._session.execute(statement).scalars().first()

    def create(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID | None,
        currency: str,
        due_date: date | None,
        tax_minor: int,
        notes: str | None,
        created_by_id: uuid.UUID,
    ) -> Invoice:
        invoice = Invoice(
            patient_id=patient_id,
            encounter_id=encounter_id,
            currency=currency,
            due_date=due_date,
            tax_minor=tax_minor,
            notes=notes,
            created_by_id=created_by_id,
            status=InvoiceStatus.DRAFT,
            # Filled in by ``add_line`` as lines are attached; a draft with no
            # lines is a legal intermediate state inside one request.
            subtotal_minor=0,
            total_minor=tax_minor,
        )
        self._session.add(invoice)
        self._session.flush()
        self._session.refresh(invoice)
        return invoice

    def add_line(
        self,
        invoice: Invoice,
        *,
        description: str,
        quantity: int,
        unit_price_minor: int,
    ) -> InvoiceLine:
        line = InvoiceLine(
            invoice_id=invoice.id,
            description=description,
            quantity=quantity,
            unit_price_minor=unit_price_minor,
            line_total_minor=quantity * unit_price_minor,
        )
        self._session.add(line)
        self._session.flush()
        return line

    def recompute_totals(self, invoice: Invoice) -> Invoice:
        """Recompute subtotal and total from the invoice's own lines.

        Idempotent, and the only place either total is ever written. Running
        it after every line change keeps the stored totals a faithful
        projection of the lines rather than a second source of truth.
        """

        subtotal = (
            self._session.execute(
                select(func.coalesce(func.sum(InvoiceLine.line_total_minor), 0)).where(
                    InvoiceLine.invoice_id == invoice.id
                )
            ).scalar_one()
            or 0
        )
        invoice.subtotal_minor = int(subtotal)
        invoice.total_minor = int(subtotal) + invoice.tax_minor
        self._session.add(invoice)
        self._session.flush()
        self._session.refresh(invoice)
        return invoice

    def update(
        self,
        invoice: Invoice,
        *,
        status: InvoiceStatus | None = None,
        issue_date: date | None = None,
        amount_paid_minor: int | None = None,
    ) -> Invoice:
        if status is not None:
            invoice.status = status
        if issue_date is not None:
            invoice.issue_date = issue_date
        if amount_paid_minor is not None:
            invoice.amount_paid_minor = amount_paid_minor
        self._session.add(invoice)
        self._session.flush()
        self._session.refresh(invoice)
        return invoice

    def list_lines(self, invoice_id: uuid.UUID) -> list[InvoiceLine]:
        statement = (
            select(InvoiceLine)
            .where(InvoiceLine.invoice_id == invoice_id)
            .order_by(InvoiceLine.created_at.asc(), InvoiceLine.id.asc())
        )
        return list(self._session.execute(statement).scalars().all())

    def count_lines(self, invoice_id: uuid.UUID) -> int:
        statement = (
            select(func.count())
            .select_from(InvoiceLine)
            .where(InvoiceLine.invoice_id == invoice_id)
        )
        return int(self._session.execute(statement).scalar_one())

    def list_paginated(
        self,
        *,
        limit: int,
        offset: int,
        patient_id: uuid.UUID | None = None,
        status: InvoiceStatus | None = None,
    ) -> tuple[list[Invoice], int]:
        statement = select(Invoice)
        count_statement = select(func.count()).select_from(Invoice)

        if patient_id is not None:
            statement = statement.where(Invoice.patient_id == patient_id)
            count_statement = count_statement.where(Invoice.patient_id == patient_id)
        if status is not None:
            statement = statement.where(Invoice.status == status)
            count_statement = count_statement.where(Invoice.status == status)

        total = self._session.execute(count_statement).scalar_one()
        statement = (
            statement.order_by(Invoice.created_at.desc(), Invoice.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total

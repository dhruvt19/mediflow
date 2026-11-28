"""Billing business logic.

Invoices, invoice lines, and payments. Three rules hold everywhere in this
module and are worth stating up front:

* **Money is an integer.** Every amount is a minor-unit integer (cents for
  USD); nothing here does floating-point arithmetic on a value that will end
  up on a financial document.
* **The server owns the totals.** ``subtotal``, ``total`` and ``balance_due``
  are computed from the lines and the payments. No caller supplies them.
* **The trail is append-only.** Lines cannot change after issuance and
  payments cannot be edited or deleted. A correction is a void plus a new
  invoice, so a balance can always be re-derived from the rows.

Authorization: billing is financial data, not clinical data. Writes are
admin-only (enforced at the endpoint); reads follow the established patient
boundary via ``PatientAccessService``, so a doctor sees only the invoices of
patients they have a documented care relationship with.

Transaction boundaries: mutating methods never commit (see ``PatientService``).
Concurrency: ``post_payment`` takes a ``FOR UPDATE`` lock on the invoice row
before it re-checks the balance, so two concurrent payments cannot both spend
the same remaining balance (see ``app.models.payment``).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.exceptions import (
    InvalidInvoiceDataError,
    InvalidStateTransitionError,
    InvoiceHasNoLinesError,
    InvoiceNotFoundError,
    InvoiceNotPayableError,
    PaymentAmountInvalidError,
)
from app.models.enums import AuditAction, InvoiceStatus
from app.models.invoice import Invoice, InvoiceLine
from app.models.payment import Payment
from app.models.user import User
from app.repositories.invoice_repository import InvoiceRepository
from app.repositories.payment_repository import PaymentRepository
from app.schemas.billing import InvoiceCreate, PaymentCreate
from app.services.audit_service import AuditService
from app.services.patient_access import PatientAccessService
from app.services.reference_validation import ReferenceValidator

#: Invoice statuses that can accept a payment. ``draft`` is not payable: an
#: invoice that has not been issued is not yet a demand for money.
PAYABLE_STATUSES: frozenset[InvoiceStatus] = frozenset(
    {InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID}
)

#: Invoice statuses that can still be voided. A settled invoice is history and
#: must not be removed from the ledger.
VOIDABLE_STATUSES: frozenset[InvoiceStatus] = frozenset({InvoiceStatus.DRAFT, InvoiceStatus.ISSUED})


class BillingService:
    """Use cases for raising invoices and posting payments against them."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._invoices = InvoiceRepository(session)
        self._payments = PaymentRepository(session)
        self._references = ReferenceValidator(session)
        self._access = PatientAccessService(session)
        self._audit = AuditService(session)

    # --- invoices --------------------------------------------------------

    def create_invoice(self, payload: InvoiceCreate, *, current_user: User) -> Invoice:
        self._access.require_read(payload.patient_id, current_user=current_user)
        self._references.require_encounter_for_patient(
            payload.encounter_id, patient_id=payload.patient_id, linked_by=current_user
        )

        invoice = self._invoices.create(
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            currency=payload.currency,
            due_date=payload.due_date,
            tax_minor=payload.tax_minor,
            notes=_trimmed(payload.notes),
            created_by_id=current_user.id,
        )
        for line in payload.lines:
            self._invoices.add_line(
                invoice,
                description=line.description.strip(),
                quantity=line.quantity,
                unit_price_minor=line.unit_price_minor,
            )
        invoice = self._invoices.recompute_totals(invoice)

        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INVOICE_CREATED.value,
            entity_type="invoice",
            entity_id=invoice.id,
            metadata={
                "patient_id": str(payload.patient_id),
                "invoice_number": invoice.invoice_number,
                "total_minor": invoice.total_minor,
                "line_count": len(payload.lines),
            },
        )
        return invoice

    def get_invoice(self, invoice_id: uuid.UUID, *, current_user: User) -> Invoice:
        return self._get_visible(invoice_id, current_user=current_user)

    def list_invoices(
        self,
        *,
        patient_id: uuid.UUID,
        limit: int,
        offset: int,
        current_user: User,
        status: InvoiceStatus | None = None,
    ) -> tuple[list[Invoice], int]:
        self._access.require_read(patient_id, current_user=current_user)
        return self._invoices.list_paginated(
            limit=limit, offset=offset, patient_id=patient_id, status=status
        )

    def list_lines(self, invoice_id: uuid.UUID, *, current_user: User) -> list[InvoiceLine]:
        invoice = self._get_visible(invoice_id, current_user=current_user)
        return self._invoices.list_lines(invoice.id)

    def list_payments(
        self, invoice_id: uuid.UUID, *, limit: int, offset: int, current_user: User
    ) -> tuple[list[Payment], int]:
        invoice = self._get_visible(invoice_id, current_user=current_user)
        return self._payments.list_for_invoice(invoice.id, limit=limit, offset=offset)

    def issue_invoice(self, invoice_id: uuid.UUID, *, current_user: User) -> Invoice:
        """Turn a draft into a demand for money.

        A draft with no lines cannot be issued: an empty invoice is a
        bookkeeping mistake, not a charge. A zero-amount invoice is issued as
        already settled rather than left forever in a state it can never leave,
        because a payment must be strictly positive.
        """

        invoice = self._get_visible(invoice_id, current_user=current_user, for_update=True)
        self._require_issueable(invoice)

        if self._invoices.count_lines(invoice.id) == 0:
            raise InvoiceHasNoLinesError()

        issue_date = datetime.now(UTC).date()
        if invoice.due_date is not None and invoice.due_date < issue_date:
            raise InvalidInvoiceDataError("due_date must not be before the issue date.")

        settled = invoice.total_minor == 0
        updated = self._invoices.update(
            invoice,
            status=InvoiceStatus.PAID if settled else InvoiceStatus.ISSUED,
            issue_date=issue_date,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INVOICE_ISSUED.value,
            entity_type="invoice",
            entity_id=updated.id,
            metadata={
                "invoice_number": updated.invoice_number,
                "total_minor": updated.total_minor,
                "status": updated.status.value,
            },
        )
        return updated

    def void_invoice(self, invoice_id: uuid.UUID, *, current_user: User) -> Invoice:
        """Void an invoice that has not been paid.

        Voiding is reserved for an invoice that carries no money yet. Once a
        payment exists the invoice is part of the money trail and cannot be
        removed from it — a real correction at that point happens outside the
        invoice (a refund) and is not modelled here.

        The invoice row is locked first, exactly as ``post_payment`` locks it,
        so a void and a payment racing on the same invoice are serialized: the
        loser sees the winner's committed state (AUD-012). The paid amount is
        read from the payment rows, not only from the cached column.
        """

        invoice = self._get_visible(invoice_id, current_user=current_user, for_update=True)
        paid_minor = max(invoice.amount_paid_minor, self._payments.sum_for_invoice(invoice.id))
        if invoice.status not in VOIDABLE_STATUSES or paid_minor != 0:
            raise InvalidStateTransitionError(
                f"Cannot void a '{invoice.status.value}' invoice with "
                f"{paid_minor} minor units already paid."
            )

        updated = self._invoices.update(invoice, status=InvoiceStatus.VOID)
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INVOICE_VOIDED.value,
            entity_type="invoice",
            entity_id=updated.id,
            metadata={"invoice_number": updated.invoice_number},
        )
        return updated

    # --- payments --------------------------------------------------------

    def post_payment(
        self, invoice_id: uuid.UUID, payload: PaymentCreate, *, current_user: User
    ) -> Payment:
        """Post a settlement against an invoice.

        The invoice row is locked for the rest of the transaction before the
        balance is read, so the "does this payment fit?" decision cannot be
        made on a stale balance. The read is deliberately repeated from the
        payment rows (not the cached column) so the cache is always checked
        against what produced it.
        """

        invoice = self._invoices.get_by_id(invoice_id, for_update=True)
        if invoice is None or not self._access.may_read(
            invoice.patient_id, current_user=current_user
        ):
            raise InvoiceNotFoundError()

        if invoice.status not in PAYABLE_STATUSES:
            raise InvoiceNotPayableError(
                f"An invoice in status '{invoice.status.value}' cannot accept a payment."
            )

        balance_due_minor = invoice.total_minor - self._payments.sum_for_invoice(invoice.id)
        if payload.amount_minor > balance_due_minor:
            raise PaymentAmountInvalidError(
                f"The payment of {payload.amount_minor} minor units exceeds the "
                f"outstanding balance of {balance_due_minor} minor units."
            )

        payment = self._payments.create(
            invoice_id=invoice.id,
            amount_minor=payload.amount_minor,
            method=payload.method,
            reference=_trimmed(payload.reference),
            paid_at=payload.paid_at or datetime.now(UTC),
            recorded_by_id=current_user.id,
        )

        amount_paid_minor = self._payments.sum_for_invoice(invoice.id)
        self._invoices.update(
            invoice,
            status=(
                InvoiceStatus.PAID
                if amount_paid_minor >= invoice.total_minor
                else InvoiceStatus.PARTIALLY_PAID
            ),
            amount_paid_minor=amount_paid_minor,
        )

        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PAYMENT_RECORDED.value,
            entity_type="payment",
            entity_id=payment.id,
            metadata={
                "invoice_id": str(invoice.id),
                "invoice_number": invoice.invoice_number,
                "amount_minor": payment.amount_minor,
                "method": payment.method.value,
            },
        )
        return payment

    # --- internals -------------------------------------------------------

    def _get_visible(
        self, invoice_id: uuid.UUID, *, current_user: User, for_update: bool = False
    ) -> Invoice:
        invoice = self._invoices.get_by_id(invoice_id, for_update=for_update)
        if invoice is None or not self._access.may_read(
            invoice.patient_id, current_user=current_user
        ):
            # Same shape as "does not exist": never confirm that an
            # unauthorized id names a real invoice.
            raise InvoiceNotFoundError()
        return invoice

    @staticmethod
    def _require_issueable(invoice: Invoice) -> None:
        if invoice.status is not InvoiceStatus.DRAFT:
            raise InvalidStateTransitionError(f"Cannot issue a '{invoice.status.value}' invoice.")


def _trimmed(value: str | None) -> str | None:
    """Normalize an optional free-text field: trimmed, and ``None`` when empty."""

    if value is None:
        return None
    stripped = value.strip()
    return stripped or None

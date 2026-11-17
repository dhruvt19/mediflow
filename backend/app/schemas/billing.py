"""Billing API schemas: invoices, invoice lines, and payments.

All monetary amounts cross the API boundary as **integer minor units** (cents
for USD) with explicit ``*_minor`` field names, never as decimals or floats and
never as a bare "amount". The suffix makes the unit unambiguous at every call
site — the single most common source of money bugs is a number whose scale is
unknown.

No schema accepts a total. ``subtotal``, ``total`` and ``balance_due`` are
always derived server-side from the lines and the payments, so a client cannot
disagree with the ledger about what is owed.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import InvoiceStatus, PaymentMethod
from app.schemas.billing_policy import MAX_INPUT_MINOR, MAX_SAFE_MINOR, normalize_currency

#: Number of chargeable lines accepted on one invoice.
MAX_LINES_PER_INVOICE = 200


class InvoiceLineCreate(BaseModel):
    """One chargeable item supplied when a draft invoice is created."""

    description: str = Field(min_length=1, max_length=500)
    quantity: int = Field(default=1, strict=True, ge=1, le=100_000)
    unit_price_minor: int = Field(strict=True, ge=0, le=MAX_INPUT_MINOR)


class InvoiceCreate(BaseModel):
    """Payload for raising a draft invoice.

    The invoice is created in ``draft`` and carries its lines in the same
    request: a draft with no lines cannot be issued, so accepting lines
    separately would only create a state the system has to reject later.
    """

    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None

    #: Product-supported ISO 4217 code, normalized to uppercase.
    currency: str = Field(default="USD", max_length=16)
    due_date: date | None = None
    #: Invoice-level tax, supplied by the caller in minor units. MediFlow does
    #: not compute tax: rates, jurisdictions and exemptions are a local
    #: accounting concern, and guessing them would put a wrong number on a
    #: financial document.
    tax_minor: int = Field(default=0, strict=True, ge=0, le=MAX_INPUT_MINOR)
    notes: str | None = Field(default=None, max_length=2000)

    lines: list[InvoiceLineCreate] = Field(min_length=1, max_length=MAX_LINES_PER_INVOICE)

    @field_validator("currency")
    @classmethod
    def _normalize_currency(cls, value: str) -> str:
        return normalize_currency(value)

    @model_validator(mode="after")
    def _require_exact_total(self) -> Self:
        total = self.tax_minor + sum(line.quantity * line.unit_price_minor for line in self.lines)
        if total > MAX_SAFE_MINOR:
            raise ValueError(f"Invoice total must not exceed {MAX_SAFE_MINOR} minor units.")
        return self


class InvoiceLinePublic(BaseModel):
    """Public representation of one invoice line."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    description: str
    quantity: int
    unit_price_minor: int
    line_total_minor: int
    created_at: datetime


class InvoicePublic(BaseModel):
    """Public representation of an invoice.

    ``invoice_number`` and ``balance_due_minor`` are derived on the model, not
    stored; they are included here so a client never has to recompute them.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None

    invoice_number: str
    status: InvoiceStatus
    issue_date: date | None
    due_date: date | None

    currency: str
    subtotal_minor: int
    tax_minor: int
    total_minor: int
    amount_paid_minor: int
    balance_due_minor: int

    notes: str | None
    created_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class PaymentCreate(BaseModel):
    """Payload for posting a payment against an invoice.

    ``amount_minor`` is validated against the outstanding balance by the
    service (which holds the invoice row lock), not here, because the check
    depends on data this payload cannot see.
    """

    amount_minor: int = Field(strict=True, gt=0, le=MAX_INPUT_MINOR)
    method: PaymentMethod
    reference: str | None = Field(default=None, max_length=100)
    #: When the money moved. Defaults to the server's clock when omitted, so a
    #: client with a skewed clock cannot backdate a payment by accident.
    paid_at: datetime | None = None


class PaymentPublic(BaseModel):
    """Public representation of one posted payment."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    amount_minor: int
    method: PaymentMethod
    reference: str | None
    paid_at: datetime
    recorded_by_id: uuid.UUID
    created_at: datetime

"""Billing endpoints: invoices, invoice lines, and payments.

RBAC (deliberate): **billing is financial data, not clinical data.** Only an
admin may raise an invoice, issue it, void it, or post a payment — the same
role that already owns patients and appointments. Reads are available to
admins and doctors, but always scoped to one patient and gated by the
established care-relationship boundary (``app.services.patient_access``), so
a doctor sees only the invoices of patients they are actually treating.

Every list and read is scoped to one patient via a required ``patient_id``: a
global "all invoices" report needs an authorization rule of its own and is
not part of this surface.

Money crosses this boundary as integer minor units only — see
``app.schemas.billing``.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_admin, require_any_role
from app.dependencies.services import get_billing_service, get_idempotency_service
from app.models.enums import InvoiceStatus
from app.models.user import User
from app.schemas.billing import (
    InvoiceCreate,
    InvoiceLinePublic,
    InvoicePublic,
    PaymentCreate,
    PaymentPublic,
)
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.billing_service import BillingService
from app.services.idempotency_service import IdempotencyService

router = APIRouter(prefix="/invoices", tags=["billing"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_invoice(
    payload: InvoiceCreate,
    current_user: User = Depends(require_admin),
    billing_service: BillingService = Depends(get_billing_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        invoice = billing_service.create_invoice(payload, current_user=current_user)
        body = InvoicePublic.model_validate(invoice).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/invoices",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


@router.get("", response_model=Page[InvoicePublic])
def list_invoices(
    patient_id: uuid.UUID,
    invoice_status: InvoiceStatus | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    billing_service: BillingService = Depends(get_billing_service),
) -> Page[InvoicePublic]:
    items, total = billing_service.list_invoices(
        patient_id=patient_id,
        limit=pagination.limit,
        offset=pagination.offset,
        current_user=current_user,
        status=invoice_status,
    )
    return Page(
        items=[InvoicePublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{invoice_id}", response_model=InvoicePublic)
def get_invoice(
    invoice_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    billing_service: BillingService = Depends(get_billing_service),
) -> InvoicePublic:
    invoice = billing_service.get_invoice(invoice_id, current_user=current_user)
    return InvoicePublic.model_validate(invoice)


@router.get("/{invoice_id}/lines", response_model=Page[InvoiceLinePublic])
def list_invoice_lines(
    invoice_id: uuid.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    billing_service: BillingService = Depends(get_billing_service),
) -> Page[InvoiceLinePublic]:
    lines = billing_service.list_lines(invoice_id, current_user=current_user)
    # An invoice carries at most MAX_LINES_PER_INVOICE lines, so they are all
    # loaded and the window applied here. The pagination envelope is still
    # honest: `total` is the real count and `offset`/`limit` really slice it.
    window = lines[pagination.offset : pagination.offset + pagination.limit]
    return Page(
        items=[InvoiceLinePublic.model_validate(line) for line in window],
        total=len(lines),
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{invoice_id}/payments", response_model=Page[PaymentPublic])
def list_invoice_payments(
    invoice_id: uuid.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    billing_service: BillingService = Depends(get_billing_service),
) -> Page[PaymentPublic]:
    items, total = billing_service.list_payments(
        invoice_id, limit=pagination.limit, offset=pagination.offset, current_user=current_user
    )
    return Page(
        items=[PaymentPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.post("/{invoice_id}/issue")
def issue_invoice(
    invoice_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    billing_service: BillingService = Depends(get_billing_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        invoice = billing_service.issue_invoice(invoice_id, current_user=current_user)
        body = InvoicePublic.model_validate(invoice).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/invoices/{invoice_id}/issue",
        payload={"invoice_id": str(invoice_id)},
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


@router.post("/{invoice_id}/void")
def void_invoice(
    invoice_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    billing_service: BillingService = Depends(get_billing_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        invoice = billing_service.void_invoice(invoice_id, current_user=current_user)
        body = InvoicePublic.model_validate(invoice).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/invoices/{invoice_id}/void",
        payload={"invoice_id": str(invoice_id)},
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


@router.post("/{invoice_id}/payments", status_code=status.HTTP_201_CREATED)
def post_payment(
    invoice_id: uuid.UUID,
    payload: PaymentCreate,
    current_user: User = Depends(require_admin),
    billing_service: BillingService = Depends(get_billing_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        payment = billing_service.post_payment(invoice_id, payload, current_user=current_user)
        body = PaymentPublic.model_validate(payment).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/invoices/{invoice_id}/payments",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )

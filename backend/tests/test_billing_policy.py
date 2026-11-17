"""Exact billing input and cross-language policy contract regressions."""

import json
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.billing import InvoiceCreate, PaymentCreate
from app.schemas.billing_policy import CURRENCY_EXPONENTS, MAX_INPUT_MINOR, MAX_SAFE_MINOR


def payload(**changes: object) -> dict:
    return {
        "patient_id": uuid.uuid4(),
        "lines": [{"description": "Charge", "unit_price_minor": 1234}],
        **changes,
    }


@pytest.mark.parametrize("currency", ["USD", "EUR", "GBP", "INR", "JPY", "KWD", "eur", " usd "])
def test_supported_currency_normalization(currency: str) -> None:
    assert (
        InvoiceCreate.model_validate(payload(currency=currency)).currency
        == currency.strip().upper()
    )


@pytest.mark.parametrize(
    "currency", ["ZZZ", "XXX", "ABC", "123", "ＵＳＤ", "usd💵", "US", "USDD", "KWD"]
)
def test_unknown_or_unicode_currency_is_rejected(currency: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceCreate.model_validate(payload(currency=currency))


def test_total_boundary_includes_tax_and_every_line() -> None:
    lines = [{"description": "Charge", "quantity": 9007, "unit_price_minor": MAX_INPUT_MINOR}]
    tax = MAX_SAFE_MINOR - 9007 * MAX_INPUT_MINOR
    invoice = InvoiceCreate.model_validate(payload(lines=lines, tax_minor=tax))
    assert (
        invoice.lines[0].quantity * invoice.lines[0].unit_price_minor + invoice.tax_minor
        == MAX_SAFE_MINOR
    )
    with pytest.raises(ValidationError):
        InvoiceCreate.model_validate(payload(lines=lines, tax_minor=tax + 1))
    with pytest.raises(ValidationError):
        InvoiceCreate.model_validate(payload(lines=lines * 2))
    with pytest.raises(ValidationError):
        InvoiceCreate.model_validate(payload(lines=[{**lines[0], "quantity": 100_000}]))


@pytest.mark.parametrize("amount", [True, "1234", 1.5, 1.0, -1, MAX_INPUT_MINOR + 1])
def test_amounts_require_bounded_json_integers(amount: object) -> None:
    with pytest.raises(ValidationError):
        InvoiceCreate.model_validate(payload(tax_minor=amount))
    with pytest.raises(ValidationError):
        InvoiceCreate.model_validate(
            payload(lines=[{"description": "Charge", "unit_price_minor": amount}])
        )
    with pytest.raises(ValidationError):
        PaymentCreate.model_validate({"amount_minor": amount, "method": "cash"})


def test_frontend_backend_policy_contract_is_identical() -> None:
    path = Path(__file__).resolve().parents[2] / "frontend/lib/billing-policy.json"
    frontend = json.loads(path.read_text(encoding="utf-8"))
    assert frontend["currencies"] == dict(CURRENCY_EXPONENTS)
    assert frontend["maxSafeMinor"] == MAX_SAFE_MINOR
    assert frontend["maxInputMinor"] == MAX_INPUT_MINOR
    assert frontend["maxQuantity"] == 100_000
    assert frontend["maxLines"] == 200

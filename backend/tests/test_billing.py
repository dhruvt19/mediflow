"""Billing tests: totals, the invoice lifecycle, payment posting, and the
rules that keep a balance un-overpayable."""

from __future__ import annotations

import re
import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.models.enums import PaymentMethod
from app.models.user import User
from app.schemas.billing import InvoiceCreate, InvoiceLineCreate, PaymentCreate
from app.schemas.billing_policy import MAX_INPUT_MINOR, MAX_SAFE_MINOR
from app.services.billing_service import BillingService
from tests.committed_cleanup import (
    committed_state,  # noqa: F401  (pytest fixture, used by name)
    shared_admin,
)
from tests.conftest import auth_header
from tests.helpers import (
    create_appointment,
    create_invoice,
    create_patient,
    post_payment,
)
from tests.raw_factories import make_patient

# These tests really COMMIT (the payment race needs independent connections),
# so they must leave the shared database as they found it — see
# ``tests.committed_cleanup``.
pytestmark = pytest.mark.usefixtures("committed_state")


@pytest.mark.parametrize("currency", ["USD", "JPY", "KWD"])
def test_billing_currency_preserves_minor_units_through_settlement(
    client: TestClient, admin_user: User, currency: str
) -> None:
    headers = auth_header(admin_user)
    patient = create_patient(client, headers)
    invoice = create_invoice(
        client,
        headers,
        patient_id=patient["id"],
        currency=currency,
        lines=[{"description": "Exact charge", "unit_price_minor": 1234}],
        tax_minor=1,
    )
    assert invoice["total_minor"] == 1235
    assert invoice["currency"] == currency
    response = client.post(f"/api/v1/invoices/{invoice['id']}/issue", headers=headers)
    assert response.status_code == 200, response.text
    payment = post_payment(client, headers, invoice_id=invoice["id"], amount_minor=1235)
    assert payment["amount_minor"] == 1235
    response = client.get(f"/api/v1/invoices/{invoice['id']}", headers=headers)
    assert response.json()["balance_due_minor"] == 0
    assert response.json()["status"] == "paid"


def test_billing_largest_exact_total_round_trips_and_overflow_is_rejected(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    patient = create_patient(client, headers)
    tax = MAX_SAFE_MINOR - 9007 * MAX_INPUT_MINOR
    body = {
        "patient_id": patient["id"],
        "tax_minor": tax,
        "lines": [
            {"description": "Boundary", "quantity": 9007, "unit_price_minor": MAX_INPUT_MINOR}
        ],
    }
    response = client.post("/api/v1/invoices", headers=headers, json=body)
    assert response.status_code == 201, response.text
    assert response.json()["total_minor"] == MAX_SAFE_MINOR
    invoice_id = response.json()["id"]
    response = client.get(f"/api/v1/invoices/{invoice_id}", headers=headers)
    assert response.json()["total_minor"] == MAX_SAFE_MINOR
    for changes in ({"tax_minor": tax + 1}, {"currency": "ZZZ"}, {"tax_minor": "1234"}):
        response = client.post("/api/v1/invoices", headers=headers, json={**body, **changes})
        assert response.status_code == 422, response.text


# --- totals ------------------------------------------------------------------


def test_totals_are_computed_from_the_lines(client: TestClient, admin_user: User) -> None:
    """No request body carries a total. A client that could disagree with the
    ledger about what is owed is a bookkeeping bug waiting to happen."""

    patient = create_patient(client, auth_header(admin_user))

    body = create_invoice(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        tax_minor=500,
        lines=[
            {"description": "Consultation", "quantity": 1, "unit_price_minor": 15000},
            {"description": "Wound dressing", "quantity": 2, "unit_price_minor": 750},
        ],
    )

    assert body["subtotal_minor"] == 16500
    assert body["tax_minor"] == 500
    assert body["total_minor"] == 17000
    assert body["amount_paid_minor"] == 0
    assert body["balance_due_minor"] == 17000
    assert body["currency"] == "USD"


def test_invoice_number_is_human_readable(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])

    assert re.fullmatch(r"INV-\d{6}", body["invoice_number"])


def test_currency_is_normalized(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"], currency="eur")

    assert body["currency"] == "EUR"


def test_a_line_total_matches_quantity_times_price(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        lines=[{"description": "Dressing", "quantity": 3, "unit_price_minor": 250}],
    )

    lines = client.get(
        f"/api/v1/invoices/{body['id']}/lines", headers=auth_header(admin_user)
    ).json()["items"]

    assert lines[0]["line_total_minor"] == 750


def test_an_invoice_cannot_be_raised_without_lines(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/invoices",
        json={"patient_id": patient["id"], "lines": []},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 422


# --- issue -------------------------------------------------------------------


def test_admin_can_issue_a_draft(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    assert body["status"] == "draft"
    assert body["issue_date"] is None

    response = client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))

    assert response.status_code == 200, response.text
    issued = response.json()
    assert issued["status"] == "issued"
    assert issued["issue_date"] == datetime.now(UTC).date().isoformat()


def test_issuing_twice_is_rejected(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))

    response = client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


def test_a_past_due_date_is_rejected_at_issue(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        due_date=(datetime.now(UTC) - timedelta(days=3)).date().isoformat(),
    )

    response = client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_invoice_data"


def test_a_zero_amount_invoice_is_issued_as_settled(client: TestClient, admin_user: User) -> None:
    """A payment must be strictly positive, so a zero-amount invoice left in
    ``issued`` could never leave it. It is settled on issue."""

    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        lines=[{"description": "Complimentary", "quantity": 1, "unit_price_minor": 0}],
    )

    response = client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "paid"
    assert response.json()["balance_due_minor"] == 0


# --- payments ----------------------------------------------------------------


def test_a_draft_cannot_accept_a_payment(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])

    response = client.post(
        f"/api/v1/invoices/{body['id']}/payments",
        json={"amount_minor": 100, "method": "cash"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invoice_not_payable"


def test_partial_payment_marks_the_invoice_partially_paid(
    client: TestClient, admin_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))

    post_payment(client, auth_header(admin_user), invoice_id=body["id"], amount_minor=10000)

    invoice = client.get(f"/api/v1/invoices/{body['id']}", headers=auth_header(admin_user)).json()
    assert invoice["status"] == "partially_paid"
    assert invoice["amount_paid_minor"] == 10000
    assert invoice["balance_due_minor"] == 5000


def test_settling_the_balance_marks_the_invoice_paid(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))
    post_payment(client, auth_header(admin_user), invoice_id=body["id"], amount_minor=10000)
    post_payment(client, auth_header(admin_user), invoice_id=body["id"], amount_minor=5000)

    invoice = client.get(f"/api/v1/invoices/{body['id']}", headers=auth_header(admin_user)).json()
    assert invoice["status"] == "paid"
    assert invoice["balance_due_minor"] == 0


def test_overpayment_is_rejected(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))

    response = client.post(
        f"/api/v1/invoices/{body['id']}/payments",
        json={"amount_minor": 999_999, "method": "cash"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "payment_amount_invalid"


def test_a_settled_invoice_cannot_accept_another_payment(
    client: TestClient, admin_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))
    post_payment(client, auth_header(admin_user), invoice_id=body["id"], amount_minor=15000)

    response = client.post(
        f"/api/v1/invoices/{body['id']}/payments",
        json={"amount_minor": 1, "method": "cash"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invoice_not_payable"


def test_a_negative_or_zero_amount_is_rejected_at_the_boundary(
    client: TestClient, admin_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))

    for amount in (0, -100):
        response = client.post(
            f"/api/v1/invoices/{body['id']}/payments",
            json={"amount_minor": amount, "method": "cash"},
            headers=auth_header(admin_user),
        )
        assert response.status_code == 422, amount


def test_payments_are_listed_newest_first(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))
    post_payment(
        client,
        auth_header(admin_user),
        invoice_id=body["id"],
        amount_minor=1000,
        reference="first",
    )
    post_payment(
        client,
        auth_header(admin_user),
        invoice_id=body["id"],
        amount_minor=2000,
        reference="second",
    )

    payments = client.get(
        f"/api/v1/invoices/{body['id']}/payments", headers=auth_header(admin_user)
    ).json()["items"]

    assert [item["reference"] for item in payments] == ["second", "first"]


# --- void --------------------------------------------------------------------


def test_a_draft_can_be_voided(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])

    response = client.post(f"/api/v1/invoices/{body['id']}/void", headers=auth_header(admin_user))

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "void"


def test_an_unpaid_issued_invoice_can_be_voided(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))

    response = client.post(f"/api/v1/invoices/{body['id']}/void", headers=auth_header(admin_user))

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "void"


def test_a_partly_paid_invoice_cannot_be_voided(client: TestClient, admin_user: User) -> None:
    """Once money is on the invoice it is part of the money trail and cannot
    be removed from it."""

    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))
    post_payment(client, auth_header(admin_user), invoice_id=body["id"], amount_minor=1000)

    response = client.post(f"/api/v1/invoices/{body['id']}/void", headers=auth_header(admin_user))

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


# --- authorization -----------------------------------------------------------


def test_only_an_admin_can_raise_an_invoice(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
    )

    response = client.post(
        "/api/v1/invoices",
        json={"patient_id": patient["id"], "lines": [{"description": "X", "quantity": 1}]},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403


def test_only_an_admin_can_post_a_payment(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    client.post(f"/api/v1/invoices/{body['id']}/issue", headers=auth_header(admin_user))
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
    )

    response = client.post(
        f"/api/v1/invoices/{body['id']}/payments",
        json={"amount_minor": 100, "method": "cash"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403


def test_doctor_can_read_an_invoice_for_a_patient_they_treat(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
    )

    response = client.get(f"/api/v1/invoices/{body['id']}", headers=auth_header(doctor_user))

    assert response.status_code == 200
    assert response.json()["id"] == body["id"]


def test_doctor_cannot_read_an_unrelated_patients_invoice(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_invoice(client, auth_header(admin_user), patient_id=patient["id"])

    response = client.get(f"/api/v1/invoices/{body['id']}", headers=auth_header(doctor_user))

    assert response.status_code == 404
    assert response.json()["error_code"] == "invoice_not_found"


def test_list_requires_a_patient_id(client: TestClient, admin_user: User) -> None:
    response = client.get("/api/v1/invoices", headers=auth_header(admin_user))

    assert response.status_code == 422


# --- concurrency -------------------------------------------------------------


def test_concurrent_payments_cannot_both_spend_the_balance(raw_session_factory) -> None:
    """The ``FOR UPDATE`` row lock is the real guarantee. Two genuinely
    concurrent transactions each try to settle the same full balance; only one
    may succeed."""

    setup = raw_session_factory()
    # One shared committed admin rather than a per-test user: audit rows are
    # append-only and reference ``users.id``, so a user created here could
    # never be removed and would eventually push real users off the paginated
    # user directory (see ``tests.committed_cleanup``).
    admin = shared_admin()
    patient = make_patient(setup, created_by_id=admin.id)
    billing = BillingService(setup)
    invoice = billing.create_invoice(
        InvoiceCreate(
            patient_id=patient.id,
            lines=[
                InvoiceLineCreate(description="Consultation", quantity=1, unit_price_minor=10000)
            ],
        ),
        current_user=admin,
    )
    billing.issue_invoice(invoice.id, current_user=admin)
    invoice_id = invoice.id
    setup.commit()
    setup.close()

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _attempt(name: str) -> None:
        session = raw_session_factory()
        try:
            local_admin = session.get(User, admin.id)
            barrier.wait()
            try:
                BillingService(session).post_payment(
                    invoice_id,
                    PaymentCreate(amount_minor=10000, method=PaymentMethod.CARD),
                    current_user=local_admin,
                )
                session.commit()
                results[name] = "success"
            except Exception as exc:  # noqa: BLE001 - recorded for the assertion
                session.rollback()
                results[name] = exc
        finally:
            session.close()

    threads = [threading.Thread(target=_attempt, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    outcomes = list(results.values())
    successes = [outcome for outcome in outcomes if outcome == "success"]
    failures = [outcome for outcome in outcomes if not isinstance(outcome, str)]

    assert len(successes) == 1, f"expected exactly one winner, got: {results}"
    assert len(failures) == 1, f"expected exactly one loser, got: {results}"
    # Which guard rejects the loser depends on which transaction wins the row
    # lock. The loser either re-reads the now-settled invoice and is told it is
    # not payable, or reaches the balance check and finds nothing left.
    assert type(failures[0]).__name__ in {
        "InvoiceNotPayableError",
        "PaymentAmountInvalidError",
    }, f"unexpected failure: {failures[0]!r}"

    verify = raw_session_factory()
    verify_admin = verify.get(User, admin.id)
    posted = BillingService(verify).list_payments(
        invoice_id, limit=10, offset=0, current_user=verify_admin
    )
    assert posted[1] == 1
    verify.close()


def test_void_and_payment_race_never_leaves_money_on_a_void_invoice(raw_session_factory) -> None:
    """AUD-012: a void and a full payment race on the same issued invoice.

    Both paths lock the invoice row, so exactly one wins each round and the
    final state is either "void with no payments" or "paid", never both.
    """

    admin = shared_admin()
    for _ in range(10):
        _race_void_against_payment(raw_session_factory, admin)


def _race_void_against_payment(raw_session_factory, admin: User) -> None:
    setup = raw_session_factory()
    patient = make_patient(setup, created_by_id=admin.id)
    billing = BillingService(setup)
    invoice = billing.create_invoice(
        InvoiceCreate(
            patient_id=patient.id,
            lines=[InvoiceLineCreate(description="Visit", quantity=1, unit_price_minor=1000)],
        ),
        current_user=admin,
    )
    billing.issue_invoice(invoice.id, current_user=admin)
    invoice_id = invoice.id
    setup.commit()
    setup.close()

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _run(name: str) -> None:
        session = raw_session_factory()
        try:
            local_admin = session.get(User, admin.id)
            service = BillingService(session)
            barrier.wait()
            try:
                if name == "void":
                    service.void_invoice(invoice_id, current_user=local_admin)
                else:
                    service.post_payment(
                        invoice_id,
                        PaymentCreate(amount_minor=1000, method=PaymentMethod.CASH),
                        current_user=local_admin,
                    )
                session.commit()
                results[name] = "success"
            except Exception as exc:  # noqa: BLE001 - recorded for the assertion
                session.rollback()
                results[name] = type(exc).__name__
        finally:
            session.close()

    threads = [threading.Thread(target=_run, args=(name,)) for name in ("void", "pay")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    assert sorted(results) == ["pay", "void"], results
    assert list(results.values()).count("success") == 1, results
    verify = raw_session_factory()
    verify_admin = verify.get(User, admin.id)
    final = BillingService(verify).get_invoice(invoice_id, current_user=verify_admin)
    payments = BillingService(verify).list_payments(
        invoice_id, limit=10, offset=0, current_user=verify_admin
    )[1]
    verify.close()
    if final.status.value == "void":
        assert payments == 0, f"payment recorded on a void invoice: {results}"
    else:
        assert final.status.value == "paid" and payments == 1, results


def test_unknown_invoice_returns_404(client: TestClient, admin_user: User) -> None:
    response = client.get(f"/api/v1/invoices/{uuid.uuid4()}", headers=auth_header(admin_user))

    assert response.status_code == 404
    assert response.json()["error_code"] == "invoice_not_found"

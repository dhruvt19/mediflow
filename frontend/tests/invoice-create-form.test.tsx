/**
 * Invoice creation form tests.
 *
 * The rule under test is the one that keeps a financial document honest: a
 * person types money in major units, and the request carries integer minor
 * units — with no total anywhere in it, because the backend owns the totals.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import { InvoiceCreateForm } from "@/components/InvoiceCreateForm";
import type { Invoice } from "@/lib/types";
import { RecordPaymentForm } from "@/components/RecordPaymentForm";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, refresh: vi.fn() }),
}));

const PATIENT_ID = "22222222-2222-2222-2222-222222222222";

function invoice(overrides: Partial<Invoice> = {}): Invoice {
  return {
    id: "11111111-1111-1111-1111-111111111111",
    patient_id: PATIENT_ID,
    encounter_id: null,
    invoice_number: "INV-000042",
    status: "draft",
    issue_date: null,
    due_date: null,
    currency: "USD",
    subtotal_minor: 15000,
    tax_minor: 0,
    total_minor: 15000,
    amount_paid_minor: 0,
    balance_due_minor: 15000,
    notes: null,
    created_by_id: "55555555-5555-5555-5555-555555555555",
    created_at: "2026-09-29T10:00:00Z",
    updated_at: "2026-09-29T10:00:00Z",
    ...overrides,
  };
}

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    status: 201,
    json: async () => invoice(),
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

function submitWithLine(description: string, quantity: string, unitPrice: string) {
  render(<InvoiceCreateForm patientId={PATIENT_ID} />);
  fireEvent.change(screen.getByLabelText("Description"), {
    target: { value: description },
  });
  fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: quantity } });
  fireEvent.change(screen.getByLabelText("Unit price"), { target: { value: unitPrice } });
  fireEvent.click(screen.getByRole("button", { name: /Create draft invoice/ }));
  return JSON.parse(fetchMock.mock.calls[0][1].body as string);
}

describe("InvoiceCreateForm", () => {
  it("converts a typed price to exact integer minor units", () => {
    const body = submitWithLine("Consultation", "1", "12.34");

    expect(body.lines[0].unit_price_minor).toBe(1234);
  });

  it("carries no total at all", () => {
    const body = submitWithLine("Consultation", "1", "12.34");

    // The backend computes subtotal, total and balance. A client that could
    // disagree with the ledger about what is owed is a bookkeeping bug.
    expect(body).not.toHaveProperty("total_minor");
    expect(body).not.toHaveProperty("subtotal_minor");
    expect(body).not.toHaveProperty("balance_due_minor");
  });

  it("multiplies quantity against the price as integers", () => {
    const body = submitWithLine("Dressing", "3", "0.25");

    expect(body.lines[0].quantity).toBe(3);
    expect(body.lines[0].unit_price_minor).toBe(25);
  });

  it("sends exactly the entered charge", () => {
    const body = submitWithLine("Consultation", "1", "12.34");

    // The second, untouched line must not become a zero-value charge.
    expect(body.lines).toHaveLength(1);
    expect(body.lines[0].description).toBe("Consultation");
  });

  it("sends tax in minor units too", () => {
    render(<InvoiceCreateForm patientId={PATIENT_ID} />);
    fireEvent.change(screen.getByLabelText("Description"), {
      target: { value: "Consultation" },
    });
    fireEvent.change(screen.getByLabelText(/^Tax/), { target: { value: "5.50" } });
    fireEvent.click(screen.getByRole("button", { name: /Create draft invoice/ }));

    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body.tax_minor).toBe(550);
  });
});

describe("strict billing form inputs", () => {
  it.each(["1e3", "-1.23", "12.345", "1,234.56", "Infinity"])("shows invalid price %s without sending a request", (price) => {
    render(<InvoiceCreateForm patientId={PATIENT_ID} />);
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Charge" } });
    fireEvent.change(screen.getByLabelText("Unit price"), { target: { value: price } });
    fireEvent.submit(screen.getByRole("button", { name: /Create draft invoice/ }).closest("form")!);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toBeTruthy();
    expect((screen.getByLabelText("Unit price") as HTMLInputElement).value).toBe(price);
  });

  it.each([["JPY", "1234", 1234], ["KWD", "1.234", 1234]])("sends %s invoice amounts in the right units", (currency, price, expected) => {
    render(<InvoiceCreateForm patientId={PATIENT_ID} />);
    fireEvent.change(screen.getByLabelText("Currency"), { target: { value: currency } });
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Charge" } });
    fireEvent.change(screen.getByLabelText("Unit price"), { target: { value: price } });
    fireEvent.submit(screen.getByRole("button", { name: /Create draft invoice/ }).closest("form")!);
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.currency).toBe(currency);
    expect(body.lines[0].unit_price_minor).toBe(expected);
  });

  it("rejects tax that takes the aggregate beyond the safe integer boundary", () => {
    render(<InvoiceCreateForm patientId={PATIENT_ID} />);
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Charge" } });
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "9007" } });
    fireEvent.change(screen.getByLabelText("Unit price"), { target: { value: "10000000000" } });
    fireEvent.change(screen.getByLabelText(/^Tax/), { target: { value: "1992547409.92" } });
    fireEvent.submit(screen.getByRole("button", { name: /Create draft invoice/ }).closest("form")!);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("exact supported range");
  });

  it.each([["JPY", "1234", 1234], ["KWD", "1.234", 1234]])("sends %s payments in the invoice currency scale", (currency, amount, expected) => {
    render(<RecordPaymentForm invoice={invoice({ currency: String(currency) })} />);
    fireEvent.change(screen.getByLabelText(/^Amount/), { target: { value: amount } });
    fireEvent.submit(screen.getByRole("button", { name: /Record payment/ }).closest("form")!);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).amount_minor).toBe(expected);
  });

  it.each(["", "0", "1e3", "-1.23", "1.234", "10000000000.01"])("rejects invalid payment %s visibly", (amount) => {
    render(<RecordPaymentForm invoice={invoice()} />);
    fireEvent.change(screen.getByLabelText(/^Amount/), { target: { value: amount } });
    fireEvent.submit(screen.getByRole("button", { name: /Record payment/ }).closest("form")!);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toBeTruthy();
  });

  it("refuses to guess the scale of an unsupported legacy invoice", () => {
    render(<RecordPaymentForm invoice={invoice({ currency: "ZZZ" })} />);
    fireEvent.change(screen.getByLabelText(/^Amount/), { target: { value: "1" } });
    fireEvent.submit(screen.getByRole("button", { name: /Record payment/ }).closest("form")!);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("Unsupported billing currency");
  });
});

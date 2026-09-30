"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { parseMinorUnits } from "@/lib/format";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Invoice, Payment, PaymentMethod } from "@/lib/types";

const METHOD_OPTIONS: PaymentMethod[] = [
  "cash",
  "card",
  "bank_transfer",
  "insurance",
  "other",
];

interface RecordPaymentFormProps {
  invoice: Invoice;
}

/**
 * Post a settlement against an invoice.
 *
 * The amount is entered in major units and converted to integer minor units
 * here, exactly once. It is never validated against the balance in the
 * browser: the backend re-checks the outstanding balance under a row lock, so
 * a stale page cannot overpay an invoice.
 */
export function RecordPaymentForm({ invoice }: RecordPaymentFormProps) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<Payment>();

  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState<PaymentMethod>("card");
  const [reference, setReference] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const result = await mutate(`/api/invoices/${invoice.id}/payments`, "POST", {
      amount_minor: parseMinorUnits(amount),
      method,
      reference: reference.trim() ? reference.trim() : null,
    });

    if (result) {
      setAmount("");
      setReference("");
      router.refresh();
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <div className="form-row">
        <label>
          Amount ({invoice.currency})
          <input
            type="number"
            min={0.01}
            step="0.01"
            required
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
        </label>
        <label>
          Method
          <select value={method} onChange={(event) => setMethod(event.target.value as PaymentMethod)}>
            {METHOD_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option.replace(/_/g, " ")}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label>
        Reference <span className="field-hint">(optional)</span>
        <input
          placeholder="Receipt, transfer or remittance id"
          value={reference}
          onChange={(event) => setReference(event.target.value)}
        />
      </label>

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading}>
        {loading ? "Posting..." : "Record payment"}
      </button>
    </form>
  );
}

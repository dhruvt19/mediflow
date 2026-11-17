"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { billingPolicy, currencyExponent, parseBillingAmount, supportedCurrencies } from "@/lib/money";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Invoice } from "@/lib/types";

interface InvoiceCreateFormProps {
  patientId: string;
  onSaved?: (invoice: Invoice) => void;
}

/**
 * Raise a draft invoice for a patient.
 *
 * The caller supplies *lines* and an optional tax amount, never a total: the
 * backend computes the subtotal, the total and the balance from the lines, so
 * the form cannot disagree with the ledger about what is owed. Amounts are
 * entered in major units for the person typing them and converted to integer
 * minor units here, exactly once, so no float arithmetic survives the trip.
 */
export function InvoiceCreateForm({ patientId, onSaved }: InvoiceCreateFormProps) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<Invoice>();

  const [currency, setCurrency] = useState("USD");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [dueDate, setDueDate] = useState("");
  const [tax, setTax] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<{ description: string; quantity: string; price: string }[]>([
    { description: "", quantity: "1", price: "0" },
  ]);

  function updateLine(index: number, changes: Partial<(typeof lines)[number]>) {
    setLines((current) =>
      current.map((line, position) => (position === index ? { ...line, ...changes } : line))
    );
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    setValidationError(null);
    let payload;
    try {
      const taxMinor = parseBillingAmount(tax, currency);
      const parsedLines = lines.map((line) => {
        if (!line.description.trim()) throw new Error("Every charge needs a description.");
        if (
          !/^[0-9]+$/.test(line.quantity) ||
          Number(line.quantity) < 1 ||
          Number(line.quantity) > billingPolicy.maxQuantity
        ) {
          throw new Error(`Quantity must be a whole number from 1 to ${billingPolicy.maxQuantity}.`);
        }
        if (!line.price.trim()) throw new Error("Enter a unit price.");
        return {
          description: line.description.trim(),
          quantity: Number(line.quantity),
          unit_price_minor: parseBillingAmount(line.price, currency),
        };
      });
      const total = parsedLines.reduce(
        (sum, line) => sum + BigInt(line.quantity) * BigInt(line.unit_price_minor),
        BigInt(taxMinor)
      );
      if (total > BigInt(billingPolicy.maxSafeMinor)) {
        throw new Error("Invoice total exceeds the exact supported range.");
      }
      payload = {
        patient_id: patientId,
        currency,
        due_date: dueDate || null,
        tax_minor: taxMinor,
        notes: notes.trim() || null,
        lines: parsedLines,
      };
    } catch (error) {
      setValidationError(error instanceof Error ? error.message : "Check the invoice amounts.");
      return;
    }
    const result = await mutate("/api/invoices", "POST", payload);

    if (result) {
      if (onSaved) {
        onSaved(result);
      } else {
        router.push(`/dashboard/patients/${patientId}/billing/${result.id}`);
      }
      router.refresh();
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <label>
        Currency
        <select value={currency} onChange={(event) => setCurrency(event.target.value)}>
          {supportedCurrencies.map((code) => (
            <option key={code} value={code}>{code}</option>
          ))}
        </select>
      </label>
      <p className="field-hint">
        {currencyExponent(currency) === 0
          ? "Enter whole amounts without a decimal point."
          : `Use a decimal point and at most ${currencyExponent(currency)} decimal places.`}
        {" "}Do not use grouping separators.
      </p>
      <fieldset>
        <legend>Charges</legend>
        {lines.map((line, index) => (
          <div className="form-row" key={index}>
            <label>
              Description
              <input
                required
                value={line.description}
                onChange={(event) => updateLine(index, { description: event.target.value })}
              />
            </label>
            <label>
              Quantity
              <input
                type="number"
                min={1}
                max={billingPolicy.maxQuantity}
                step={1}
                required
                value={line.quantity}
                onChange={(event) =>
                  updateLine(index, { quantity: event.target.value })
                }
              />
            </label>
            <label>
              Unit price
              <input
                type="text"
                inputMode="decimal"
                required
                value={line.price}
                onChange={(event) =>
                  updateLine(index, {
                    price: event.target.value,
                  })
                }
              />
            </label>
            {lines.length > 1 && (
              <button
                type="button"
                className="secondary"
                onClick={() => setLines((current) => current.filter((_, i) => i !== index))}
              >
                Remove
              </button>
            )}
          </div>
        ))}
        <button
          type="button"
          className="secondary"
          disabled={lines.length >= billingPolicy.maxLines}
          onClick={() =>
            setLines((current) => [
              ...current,
              { description: "", quantity: "1", price: "0" },
            ])
          }
        >
          Add another line
        </button>
      </fieldset>

      <div className="form-row">
        <label>
          Tax <span className="field-hint">(optional)</span>
          <input
            type="text"
            inputMode="decimal"
            value={tax}
            onChange={(event) => setTax(event.target.value)}
          />
        </label>
        <label>
          Due date <span className="field-hint">(optional)</span>
          <input type="date" value={dueDate} onChange={(event) => setDueDate(event.target.value)} />
        </label>
      </div>

      <label>
        Notes <span className="field-hint">(optional)</span>
        <textarea value={notes} onChange={(event) => setNotes(event.target.value)} />
      </label>

      <ErrorBanner message={validationError || error} />

      <button type="submit" disabled={loading}>
        {loading ? "Saving..." : "Create draft invoice"}
      </button>
    </form>
  );
}

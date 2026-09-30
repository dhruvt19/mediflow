"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { parseMinorUnits } from "@/lib/format";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Invoice, InvoiceLineInput } from "@/lib/types";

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

  const [dueDate, setDueDate] = useState("");
  const [tax, setTax] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<InvoiceLineInput[]>([
    { description: "", quantity: 1, unit_price_minor: 0 },
  ]);

  function updateLine(index: number, changes: Partial<InvoiceLineInput>) {
    setLines((current) =>
      current.map((line, position) => (position === index ? { ...line, ...changes } : line))
    );
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const result = await mutate("/api/invoices", "POST", {
      patient_id: patientId,
      due_date: dueDate || null,
      tax_minor: parseMinorUnits(tax),
      notes: notes.trim() ? notes.trim() : null,
      lines: lines
        .filter((line) => line.description.trim())
        .map((line) => ({
          description: line.description.trim(),
          quantity: line.quantity,
          unit_price_minor: line.unit_price_minor,
        })),
    });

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
      <fieldset>
        <legend>Charges</legend>
        {lines.map((line, index) => (
          <div className="form-row" key={index}>
            <label>
              Description
              <input
                required={index === 0}
                value={line.description}
                onChange={(event) => updateLine(index, { description: event.target.value })}
              />
            </label>
            <label>
              Quantity
              <input
                type="number"
                min={1}
                required
                value={line.quantity}
                onChange={(event) =>
                  updateLine(index, { quantity: Math.max(1, Number(event.target.value) || 1) })
                }
              />
            </label>
            <label>
              Unit price
              <input
                type="number"
                min={0}
                step="0.01"
                required
                value={(line.unit_price_minor / 100).toFixed(2)}
                onChange={(event) =>
                  updateLine(index, {
                    unit_price_minor: parseMinorUnits(event.target.value),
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
          onClick={() =>
            setLines((current) => [
              ...current,
              { description: "", quantity: 1, unit_price_minor: 0 },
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
            type="number"
            min={0}
            step="0.01"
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

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading}>
        {loading ? "Saving..." : "Create draft invoice"}
      </button>
    </form>
  );
}

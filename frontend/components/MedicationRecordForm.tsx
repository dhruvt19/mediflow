"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { MedicationRecord, MedicationStatus } from "@/lib/types";

const STATUS_OPTIONS: MedicationStatus[] = ["active", "on_hold", "stopped", "completed"];

interface MedicationRecordFormProps {
  patientId: string;
  /** Present when correcting an existing entry; absent when adding one. */
  record?: MedicationRecord;
  onSaved?: () => void;
}

/**
 * Add or correct one entry in a patient's medication history.
 *
 * Every field except the name is optional and left empty by default: a real
 * history entry is frequently partial, and a form that demands a dose or a
 * start date pushes staff into inventing one. Nothing here is a prescription —
 * the form records what has been asserted, and the backend never orders,
 * renews or checks anything.
 */
export function MedicationRecordForm({
  patientId,
  record,
  onSaved,
}: MedicationRecordFormProps) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<MedicationRecord>();

  const [name, setName] = useState(record?.name ?? "");
  const [strength, setStrength] = useState(record?.strength ?? "");
  const [dose, setDose] = useState(record?.dose ?? "");
  const [route, setRoute] = useState(record?.route ?? "");
  const [frequency, setFrequency] = useState(record?.frequency ?? "");
  const [indication, setIndication] = useState(record?.indication ?? "");
  const [status, setStatus] = useState<MedicationStatus>(record?.status ?? "active");
  const [startDate, setStartDate] = useState(record?.start_date ?? "");
  const [endDate, setEndDate] = useState(record?.end_date ?? "");
  const [notes, setNotes] = useState(record?.notes ?? "");

  const isEdit = Boolean(record);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const payload = {
      name: name.trim(),
      strength: optional(strength),
      dose: optional(dose),
      route: optional(route),
      frequency: optional(frequency),
      indication: optional(indication),
      status,
      start_date: startDate || null,
      end_date: endDate || null,
      notes: optional(notes),
    };

    const result = await mutate(
      isEdit ? `/api/medication-records/${record?.id}` : "/api/medication-records",
      isEdit ? "PATCH" : "POST",
      // Edits name the version they were made against (AUD-050).
      isEdit ? { ...payload, version: record?.version } : { patient_id: patientId, ...payload }
    );

    if (result) {
      if (onSaved) {
        onSaved();
      } else {
        router.push(`/dashboard/patients/${patientId}/medications`);
      }
      router.refresh();
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <label>
        Medication name
        <input required value={name} onChange={(event) => setName(event.target.value)} />
      </label>

      <div className="form-row">
        <label>
          Strength <span className="field-hint">(optional)</span>
          <input
            placeholder="e.g. 500 mg"
            value={strength}
            onChange={(event) => setStrength(event.target.value)}
          />
        </label>
        <label>
          Dose <span className="field-hint">(optional)</span>
          <input
            placeholder="e.g. 1 tablet"
            value={dose}
            onChange={(event) => setDose(event.target.value)}
          />
        </label>
      </div>

      <div className="form-row">
        <label>
          Route <span className="field-hint">(optional)</span>
          <input
            placeholder="e.g. oral"
            value={route}
            onChange={(event) => setRoute(event.target.value)}
          />
        </label>
        <label>
          Frequency <span className="field-hint">(optional)</span>
          <input
            placeholder="e.g. twice daily"
            value={frequency}
            onChange={(event) => setFrequency(event.target.value)}
          />
        </label>
      </div>

      <label>
        Indication <span className="field-hint">(optional)</span>
        <input value={indication} onChange={(event) => setIndication(event.target.value)} />
      </label>

      <div className="form-row">
        <label>
          Status
          <select value={status} onChange={(event) => setStatus(event.target.value as MedicationStatus)}>
            {STATUS_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option.replace(/_/g, " ")}
              </option>
            ))}
          </select>
        </label>
        <label>
          Start date <span className="field-hint">(optional)</span>
          <input
            type="date"
            value={startDate}
            onChange={(event) => setStartDate(event.target.value)}
          />
        </label>
        <label>
          End date <span className="field-hint">(optional)</span>
          <input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} />
        </label>
      </div>

      <label>
        Notes <span className="field-hint">(optional)</span>
        <textarea value={notes} onChange={(event) => setNotes(event.target.value)} />
      </label>

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading}>
        {loading ? "Saving..." : isEdit ? "Save changes" : "Add to history"}
      </button>
    </form>
  );
}

function optional(value: string): string | null {
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

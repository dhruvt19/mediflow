"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { IntakeRecord } from "@/lib/types";

interface IntakeFormProps {
  encounterId: string;
  mode: "create" | "edit";
  intake?: IntakeRecord;
}

function fieldAsString(fields: Record<string, unknown> | undefined, key: string): string {
  const value = fields?.[key];
  return typeof value === "string" ? value : "";
}

/**
 * A fixed set of common intake fields rather than a raw JSON textarea —
 * this is Phase 2's manual intake (no OCR/NLP/AI, Phase 2 spec Section
 * 9), so a plain form is both the simplest and the most honest UI for it.
 * `chief_complaint` is the one field the backend's manual completeness
 * check actually requires (see `IntakeService.REQUIRED_INTAKE_FIELDS`).
 */
export function IntakeForm({ encounterId, mode, intake }: IntakeFormProps) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<IntakeRecord>();

  const [chiefComplaint, setChiefComplaint] = useState(
    fieldAsString(intake?.structured_fields, "chief_complaint")
  );
  const [allergies, setAllergies] = useState(fieldAsString(intake?.structured_fields, "allergies"));
  const [medications, setMedications] = useState(
    fieldAsString(intake?.structured_fields, "current_medications")
  );
  const [notes, setNotes] = useState(fieldAsString(intake?.structured_fields, "notes"));

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const structuredFields: Record<string, string> = { chief_complaint: chiefComplaint };
    if (allergies.trim()) structuredFields.allergies = allergies.trim();
    if (medications.trim()) structuredFields.current_medications = medications.trim();
    if (notes.trim()) structuredFields.notes = notes.trim();

    const result =
      mode === "create"
        ? await mutate(`/api/encounters/${encounterId}/intake-records`, "POST", {
            structured_fields: structuredFields,
          })
        : await mutate(`/api/encounters/${encounterId}/intake-records/${intake?.id}`, "PATCH", {
            structured_fields: structuredFields,
            // The version this edit was made against; a stale one is a 409 (AUD-050).
            version: intake?.version,
          });

    if (result) {
      router.push(`/dashboard/encounters/${encounterId}`);
      router.refresh();
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <label>
        Chief complaint
        <input
          required
          value={chiefComplaint}
          onChange={(event) => setChiefComplaint(event.target.value)}
        />
      </label>
      <label>
        Allergies <span className="field-hint">(optional)</span>
        <input value={allergies} onChange={(event) => setAllergies(event.target.value)} />
      </label>
      <label>
        Current medications <span className="field-hint">(optional)</span>
        <input value={medications} onChange={(event) => setMedications(event.target.value)} />
      </label>
      <label>
        Notes <span className="field-hint">(optional)</span>
        <textarea rows={4} value={notes} onChange={(event) => setNotes(event.target.value)} />
      </label>

      <ErrorBanner message={error} />

      <button type="submit" disabled={loading}>
        {loading ? "Saving…" : mode === "create" ? "Record intake" : "Save changes"}
      </button>
    </form>
  );
}

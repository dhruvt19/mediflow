"use client";

import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { IntakeStateView, SymptomIntake, SymptomReport } from "@/lib/types";

interface SymptomIntakeFormProps {
  sessionId: string;
  onSubmitted: (view: IntakeStateView) => void;
  /** The reason for visit given at the identify step (AUD-048). */
  initialChiefConcern?: string | null;
}

interface SymptomDraft {
  name: string;
  description: string;
  onset: string;
  duration: string;
  severity: string;
  associated: string;
  concerns: string;
}

const EMPTY_SYMPTOM: SymptomDraft = {
  name: "",
  description: "",
  onset: "",
  duration: "",
  severity: "",
  associated: "",
  concerns: "",
};

/**
 * Structured reason-for-visit intake. Captures what the patient reports and
 * nothing else: any field the patient did not state is sent as `null`, never
 * inferred from the rest of the description.
 */
export function SymptomIntakeForm({
  sessionId,
  onSubmitted,
  initialChiefConcern,
}: SymptomIntakeFormProps) {
  const { mutate, loading, error } = useJsonMutation<IntakeStateView>();

  const [chiefConcern, setChiefConcern] = useState(initialChiefConcern ?? "");
  const [symptoms, setSymptoms] = useState<SymptomDraft[]>([{ ...EMPTY_SYMPTOM }]);

  function update(index: number, patch: Partial<SymptomDraft>) {
    setSymptoms((current) =>
      current.map((symptom, position) => (position === index ? { ...symptom, ...patch } : symptom))
    );
  }

  function toReport(draft: SymptomDraft): SymptomReport | null {
    const name = draft.name.trim();
    if (!name) return null;
    return {
      name,
      description: draft.description.trim(),
      onset: draft.onset.trim() || null,
      duration: draft.duration.trim() || null,
      severity: draft.severity.trim() || null,
      patient_stated_associated_symptoms: splitList(draft.associated),
      patient_stated_concerns: splitList(draft.concerns),
    };
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload: SymptomIntake = {
      chief_concern: chiefConcern.trim(),
      symptoms: symptoms.map(toReport).filter((report): report is SymptomReport => report !== null),
    };
    const result = await mutate(`/api/patient-intake/${sessionId}/symptoms`, "POST", payload);
    if (result) onSubmitted(result);
  }

  return (
    <section className="card">
      <h2>Reason for today&apos;s visit</h2>
      <p className="muted">
        Describe what the patient is reporting. Leave a field blank if the
        patient did not state it - nothing here will be filled in for them.
      </p>

      <form className="form" onSubmit={handleSubmit}>
        <label>
          Chief concern
          <textarea
            required
            rows={3}
            value={chiefConcern}
            onChange={(event) => setChiefConcern(event.target.value)}
          />
        </label>

        {symptoms.map((symptom, index) => (
          <fieldset key={index} className="card">
            <legend>Symptom {index + 1}</legend>
            <label>
              Symptom
              <input
                value={symptom.name}
                onChange={(event) => update(index, { name: event.target.value })}
              />
            </label>
            <label>
              Description
              <textarea
                rows={2}
                value={symptom.description}
                onChange={(event) => update(index, { description: event.target.value })}
              />
            </label>
            <div className="form-row">
              <label>
                Onset
                <input
                  value={symptom.onset}
                  onChange={(event) => update(index, { onset: event.target.value })}
                />
              </label>
              <label>
                Duration
                <input
                  value={symptom.duration}
                  onChange={(event) => update(index, { duration: event.target.value })}
                />
              </label>
              <label>
                Severity
                <input
                  value={symptom.severity}
                  onChange={(event) => update(index, { severity: event.target.value })}
                />
              </label>
            </div>
            <label>
              Other symptoms the patient mentioned
              <input
                value={symptom.associated}
                onChange={(event) => update(index, { associated: event.target.value })}
              />
            </label>
            <label>
              Concerns the patient raised
              <input
                value={symptom.concerns}
                onChange={(event) => update(index, { concerns: event.target.value })}
              />
            </label>
          </fieldset>
        ))}

        <button
          type="button"
          className="secondary"
          onClick={() => setSymptoms((current) => [...current, { ...EMPTY_SYMPTOM }])}
        >
          Add another symptom
        </button>

        <ErrorBanner message={error} />

        <button type="submit" disabled={loading}>
          {loading ? "Saving..." : "Continue"}
        </button>
      </form>
    </section>
  );
}

function splitList(value: string): string[] {
  return value
    .split(/[,;]/)
    .map((entry) => entry.trim())
    .filter((entry) => entry.length > 0);
}

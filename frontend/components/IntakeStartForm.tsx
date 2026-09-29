"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PatientIdentityPanel } from "@/components/PatientIdentityPanel";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type {
  PatientIdentity,
  PatientMatchResult,
} from "@/lib/types";

interface StartResponse {
  state: { session_id: string };
}

/**
 * Opens a new intake interview: capture the reason for today's visit and
 * identify the patient, then hand off to the interview workflow. An ambiguous
 * match is never auto-resolved - the interviewer must choose explicitly.
 */
export function IntakeStartForm() {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<StartResponse>();

  const [reasonForVisit, setReasonForVisit] = useState("");
  const [statusNote, setStatusNote] = useState<string | null>(null);

  async function handleResolved(
    _match: PatientMatchResult,
    resolvedPatientId: string | null,
    identity: PatientIdentity
  ) {
    if (!reasonForVisit.trim()) {
      setStatusNote("Please state the reason for today's visit first.");
      return;
    }

    setStatusNote(null);
    const result = await mutate("/api/patient-intake", "POST", {
      identity,
      reason_for_visit: reasonForVisit.trim(),
      resolved_patient_id: resolvedPatientId,
    });
    if (result) {
      router.push(`/dashboard/intake/${result.state.session_id}`);
      router.refresh();
    }
  }

  return (
    <div className="stack">
      <section className="card">
        <h2>Reason for today&apos;s visit</h2>
        <label>
          Chief concern
          <textarea
            required
            rows={3}
            value={reasonForVisit}
            onChange={(event) => setReasonForVisit(event.target.value)}
          />
        </label>
      </section>

      <PatientIdentityPanel onResolved={handleResolved} />

      {statusNote && <p className="muted">{statusNote}</p>}
      {loading && <p className="muted">Starting the intake...</p>}

      <ErrorBanner message={error} />
    </div>
  );
}

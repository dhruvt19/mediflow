"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";

import { ErrorBanner } from "@/components/ErrorBanner";
import { IntakeAnswerReview } from "@/components/intake/IntakeAnswerReview";
import { PatientForm } from "@/components/PatientForm";
import { PatientHistoryPanel } from "@/components/PatientHistoryPanel";
import { ProgressiveQuestion } from "@/components/ProgressiveQuestion";
import { SymptomIntakeForm } from "@/components/SymptomIntakeForm";
import { Button } from "@/components/ui/Button";
import { confirmAction } from "@/lib/alerts";
import { INTAKE_STEP_LABELS, intakeStepNumber, isTerminalStatus } from "@/lib/intake-steps";
import { IdempotentSubmitter, jsonSubmissionFingerprint } from "@/lib/idempotent-submission";
import { clientFetch } from "@/lib/client-transport";
import { useJsonMutation } from "@/lib/use-json-mutation";
import { formatDateTime } from "@/lib/format";
import type { Encounter, Page, IntakeStateView, PatientHistory } from "@/lib/types";

/** Identify-step details as PatientForm starting values (AUD-048). */
function prefillDemographics(view: IntakeStateView) {
  const prefill = view.prefill;
  if (!prefill) return undefined;
  return {
    first_name: prefill.first_name ?? undefined,
    last_name: prefill.last_name ?? undefined,
    date_of_birth: prefill.date_of_birth ?? undefined,
    phone_number: prefill.phone_number ?? undefined,
    email: prefill.email ?? undefined,
  };
}

interface PatientIntakeWorkflowProps {
  sessionId: string;
  initialView: IntakeStateView;
  canAttachVisit?: boolean;
}

type HistoryState =
  | { status: "loading" }
  | { status: "ready"; history: PatientHistory }
  | { status: "unavailable" };

/**
 * Drives one intake interview from identification through completion.
 *
 * The step shown at any moment comes from the backend's `status`, never from
 * client-side assumptions about how far the interview has progressed. Every
 * mutation returns the new view, so the client never has to guess what
 * changed.
 *
 * The frontend never synthesizes clinical information. In particular, "history
 * could not be loaded" is rendered as *unavailable*, never as "the patient has
 * no history".
 */
export function PatientIntakeWorkflow({ sessionId, initialView, canAttachVisit = false }: Readonly<PatientIntakeWorkflowProps>) {
  const [view, setView] = useState<IntakeStateView>(initialView);
  const [loadError, setLoadError] = useState<string | null>(null);
  const completeMutation = useJsonMutation<IntakeStateView>();
  const abandonMutation = useJsonMutation<IntakeStateView>();

  // Reload is an explicit user action, not an effect: the server already
  // provides the initial view, and every mutation returns the updated one.
  const refresh = useCallback(async () => {
    try {
      const response = await fetch(`/api/patient-intake/${sessionId}`, { cache: "no-store" });
      const body = (await response.json()) as IntakeStateView | { message: string };
      if (!response.ok) {
        setLoadError("message" in body ? body.message : "Failed to load the intake session.");
        return;
      }
      setLoadError(null);
      setView(body as IntakeStateView);
    } catch {
      setLoadError("Network error while loading the intake session.");
    }
  }, [sessionId]);

  async function handleComplete() {
    const result = await completeMutation.mutate(
      `/api/patient-intake/${sessionId}/complete`,
      "POST",
      {}
    );
    if (result) setView(result);
  }

  async function handleAbandon() {
    // AUD-043: abandoning closes the interview for good, so ask first.
    const confirmed = await confirmAction({
      title: "Abandon this intake?",
      text: "The interview is closed and cannot be continued. Answers given so far are not recorded as complete.",
      confirmLabel: "Abandon intake",
      cancelLabel: "Keep interviewing",
      tone: "danger",
    });
    if (!confirmed) return;
    const result = await abandonMutation.mutate(
      `/api/patient-intake/${sessionId}/abandon`,
      "POST",
      {}
    );
    if (result) setView(result);
  }

  const step = intakeStepNumber(view.status);
  const returning = view.state.flow === "returning_patient";

  return (
    <div className="stack">
      <ol className="progress" aria-label="Intake progress">
        {INTAKE_STEP_LABELS.map((label, index) => (
          <li
            key={label}
            className={index < step ? "complete" : ""}
            aria-current={index + 1 === step ? "step" : undefined}
          >
            {index + 1}. {label}
          </li>
        ))}
      </ol>

      <ErrorBanner message={loadError ?? completeMutation.error ?? abandonMutation.error} />

      {view.status === "identifying" && (
        <p className="empty-state">
          This intake has not identified a patient yet. Go back and identify the patient first.
        </p>
      )}

      {view.status === "needs_demographics" && (
        <section className="card">
          <h2>Demographics</h2>
          <p className="muted">
            Required details are needed before the patient record is created. Nothing is created
            until you submit this form.
          </p>
          <PatientForm
            mode="create"
            submitPath={`/api/patient-intake/${sessionId}/demographics`}
            submitLabel="Save demographics"
            onSaved={() => void refresh()}
            initialValues={prefillDemographics(view)}
          />
        </section>
      )}

      {view.status === "needs_symptoms" && (
        <>
          {returning && <HistorySection sessionId={sessionId} />}
          <SymptomIntakeForm
            sessionId={sessionId}
            onSubmitted={(next) => setView(next)}
            initialChiefConcern={view.prefill?.reason_for_visit}
          />
        </>
      )}

      {view.status === "questioning" && (
        <>
          {returning && <HistorySection sessionId={sessionId} />}
          <ProgressiveQuestion
            sessionId={sessionId}
            question={view.state.current_question}
            state={view.state}
            onChanged={(next) => setView(next)}
          />
        </>
      )}

      {view.status === "ready_for_review" && (
        <section className="card">
          <h2>Ready for review</h2>
          <p>
            The interview collected the required information. Completing the intake hands it to the
            clinician workflow - it does not produce a diagnosis.
          </p>
          <dl>
            <dt>Questions answered</dt>
            <dd>{view.state.answers.length}</dd>
            <dt>Declined / unavailable</dt>
            <dd>{view.state.skipped_questions.length}</dd>
            <dt>Still missing</dt>
            <dd>{view.state.missing_information.length ? view.state.missing_information.join(", ") : "None"}</dd>
            <dt>Chief concern</dt>
            <dd>{String(view.state.known_information["chief_concern"] ?? "—")}</dd>
          </dl>
          <IntakeAnswerReview state={view.state} />
          <div className="button-row">
            <button
              type="button"
              onClick={() => void handleComplete()}
              disabled={completeMutation.loading}
            >
              {completeMutation.loading ? "Completing..." : "Complete intake"}
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => void handleAbandon()}
              disabled={abandonMutation.loading}
            >
              Abandon intake
            </button>
          </div>
        </section>
      )}

      {view.status === "completed" && (
        <section className="card">
          <h2>Intake complete</h2>
          <p>The interview has been saved.</p>
          {canAttachVisit && view.state.patient_id ? (
            <TransferToEncounterForm sessionId={sessionId} patientId={view.state.patient_id} />
          ) : (
            <p className="muted">An administrator can attach these answers to the patient’s visit.</p>
          )}
        </section>
      )}

      {view.status === "abandoned" && (
        <section className="card">
          <h2>Intake abandoned</h2>
          <p className="empty-state">
            This intake session is closed and cannot be continued. No clinical information was
            recorded as complete.
          </p>
        </section>
      )}

      {!isTerminalStatus(view.status) &&
        view.status !== "identifying" &&
        view.status !== "ready_for_review" && (
        <button
          type="button"
          className="secondary"
          onClick={() => void handleAbandon()}
          disabled={abandonMutation.loading}
        >
          Abandon intake
        </button>
      )}
    </div>
  );
}

/**
 * History for a returning patient, with four genuinely distinct states.
 *
 * `loading` and `unavailable` are not the same as `has_history: false`, and
 * the UI never conflates them.
 */
function HistorySection({ sessionId }: { sessionId: string }) {
  const [state, setState] = useState<HistoryState>({ status: "loading" });
  const requested = useRef(false);

  const load = useCallback(async () => {
    setState({ status: "loading" });
    try {
      const response = await fetch(`/api/patient-intake/${sessionId}/history`, {
        cache: "no-store",
      });
      if (!response.ok) {
        setState({ status: "unavailable" });
        return;
      }
      setState({ status: "ready", history: (await response.json()) as PatientHistory });
    } catch {
      setState({ status: "unavailable" });
    }
  }, [sessionId]);

  useEffect(() => {
    if (requested.current) return;
    requested.current = true;
    void load();
  }, [load]);

  return (
    <section className="card">
      <h2>Documented history</h2>

      {state.status === "loading" && (
        <p className="muted" role="status">
          Loading documented history&hellip;
        </p>
      )}

      {state.status === "unavailable" && (
        <div>
          <p className="empty-state">
            Documented history is unavailable right now. This does <strong>not</strong> mean the
            patient has no history.
          </p>
          <button type="button" className="secondary" onClick={() => void load()}>
            Try again
          </button>
        </div>
      )}

      {state.status === "ready" && !state.history.has_history && (
        <p className="empty-state">No previous encounters are on record.</p>
      )}

      {state.status === "ready" && state.history.has_history && (
        <PatientHistoryPanel history={state.history} />
      )}
    </section>
  );
}

type TransferResult = {
  encounter_id: string;
  intake_record_id: string;
  replayed: boolean;
};

function TransferToEncounterForm({ sessionId, patientId }: Readonly<{ sessionId: string; patientId: string }>) {
  const [submitter] = useState(() => new IdempotentSubmitter());
  const [encounterId, setEncounterId] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<TransferResult | null>(null);
  const [visits, setVisits] = useState<Encounter[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setLoading(true);
      setLoadError(null);
      setEncounterId("");
      try {
        const items: Encounter[] = [];
        let offset = 0;
        while (true) {
          const query = new URLSearchParams({ patient_id: patientId, limit: "100", offset: String(offset) });
          const response = await fetch(`/api/encounters?${query}`, {
            cache: "no-store", signal: controller.signal,
          });
          if (!response.ok) throw new Error("Unable to load visits.");
          const page = await response.json() as Page<Encounter>;
          items.push(...page.items);
          offset += page.items.length;
          if (offset >= page.total) break;
          if (!page.items.length) throw new Error("Unable to load all visits.");
        }
        if (controller.signal.aborted) return;
        const active = items.filter((visit) => visit.patient_id === patientId &&
          (visit.status === "scheduled" || visit.status === "in_progress"));
        setVisits(active);
        setEncounterId(active.length === 1 ? active[0].id : "");
      } catch {
        if (!controller.signal.aborted) setLoadError("Visits could not be loaded. Please try again.");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [patientId, reload]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (pending || submitter.busy || loading || loadError || !visits.some((visit) => visit.id === encounterId)) return;
    setPending(true);
    setError(null);
    const path = `/api/patient-intake/${sessionId}/transfer-to-encounter`;
    const payload = { encounter_id: encounterId.trim() };
    const response = await submitter.submit<TransferResult>(
      { fingerprint: jsonSubmissionFingerprint("POST", path, { payload }) },
      (idempotencyKey) =>
        clientFetch(path, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": idempotencyKey,
          },
          body: JSON.stringify(payload),
        }),
      () => "The interview could not be attached to this visit."
    );
    setPending(false);
    if (response.kind !== "success") {
      if (response.kind === "failure") {
        setError(response.message);
      }
      return;
    }
    setResult(response.data);
  }

  if (result) return (
    <div>
      <p><output>Interview attached to the visit.</output></p>
      <Link href={`/dashboard/encounters/${result.encounter_id}`}>Open visit</Link>
    </div>
  );

  return (
    <form className="stack-form" onSubmit={onSubmit} aria-label="Attach interview to visit">
      <p className="field-hint">Choose the visit that should receive these answers.</p>
      {loading && <p><output>Loading visits…</output></p>}
      {loadError && <ErrorBanner message={loadError} />}
      {!loading && !loadError && visits.length === 0 && <p>No open visits for this patient yet. Create a visit, then return here.</p>}
      {!loading && !loadError && visits.length > 0 && <>
      <label className="field">
        <span className="field-label">Patient visit</span>
        <select
          className="input"
          value={encounterId}
          onChange={(e) => setEncounterId(e.target.value)}
          required
          disabled={pending}
        >
          <option value="" disabled>Select a visit</option>
          {visits.map((visit) => <option key={visit.id} value={visit.id}>
            {formatDateTime(visit.created_at)} — {visit.reason} ({visit.status === "in_progress" ? "In progress" : "Scheduled"})
          </option>)}
        </select>
      </label>
      <Button type="submit" disabled={pending || !encounterId.trim()}>
        {pending ? "Attaching…" : "Attach to visit"}
      </Button>
      </>}
      {!loading && <div className="button-row">
        <Link href={`/dashboard/encounters/new?patientId=${encodeURIComponent(patientId)}`} target="_blank" rel="noopener noreferrer">Create visit (new tab)</Link>
        <Button type="button" disabled={pending} onClick={() => setReload((value) => value + 1)}>Refresh visits</Button>
      </div>}
      {error && <ErrorBanner message={error} />}
    </form>
  );
}

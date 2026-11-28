"use client";

import { useCallback, useRef, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { ClinicalContext } from "@/components/pre-visit/ClinicalContext";
import { SummaryNarrative } from "@/components/pre-visit/SummaryNarrative";
import { useJsonMutation } from "@/lib/use-json-mutation";
import {
  GENERATION_STATUS_LABEL,
  formatDateTime,
  hasTruncatedEvidence,
} from "@/lib/pre-visit";
import type { PreVisitSummary, PreVisitSummaryRequest } from "@/lib/types";

interface PreVisitCopilotProps {
  patientId: string;
  encounterId: string | null;
  patientLabel: string;
  encounterLabel: string | null;
  /**
   * Summaries already generated for this patient, newest first. Empty means
   * "none generated yet" - it does NOT mean the patient has no history.
   */
  initialSummaries: PreVisitSummary[];
}

type ViewState =
  | { kind: "initial" }
  | { kind: "generating" }
  | { kind: "ready"; summary: PreVisitSummary; showHistory: boolean }
  | { kind: "failed"; message: string };

/**
 * Doctor-facing pre-visit review surface.
 *
 * Epistemic separation is the point of this feature: what the record contains,
 * what the model synthesized from it, what is missing, and what conflicts are
 * rendered as four distinct things and are never collapsed into one "AI
 * answer" card.
 *
 * Summaries are immutable and append-only. There is deliberately no edit,
 * update or delete action anywhere in this feature - regenerating creates a
 * new immutable generation.
 */
export function PreVisitCopilot({
  patientId,
  encounterId,
  patientLabel,
  encounterLabel,
  initialSummaries,
}: PreVisitCopilotProps) {
  const generate = useJsonMutation<PreVisitSummary>();
  const inFlight = useRef(false);
  const [summaries, setSummaries] = useState<PreVisitSummary[]>(initialSummaries);
  const [view, setView] = useState<ViewState>(() =>
    initialSummaries.length > 0
      ? { kind: "ready", summary: initialSummaries[0], showHistory: false }
      : { kind: "initial" }
  );

  const handleGenerate = useCallback(
    async (event: React.FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      // One request per click: a second click during an active request is
      // ignored outright rather than queued behind an idempotency key.
      if (inFlight.current || generate.loading) return;
      inFlight.current = true;
      setView({ kind: "generating" });

      const request: PreVisitSummaryRequest = {
        patient_id: patientId,
        encounter_id: encounterId,
      };
      const created = await generate.mutate("/api/pre-visit-summaries", "POST", request);
      inFlight.current = false;

      if (created) {
        setSummaries((current) => [created, ...current.filter((item) => item.id !== created.id)]);
        setView({ kind: "ready", summary: created, showHistory: false });
      } else {
        setView({
          kind: "failed",
          message: generate.error ?? "The pre-visit summary could not be generated.",
        });
      }
    },
    [encounterId, generate, patientId]
  );

  const selected = view.kind === "ready" ? view.summary : null;

  return (
    <section className="card" aria-labelledby="pre-visit-heading">
      <div className="page-header">
        <div>
          <h2 id="pre-visit-heading">Pre-Visit Copilot</h2>
          <p className="muted">
            {patientLabel}
            {encounterLabel ? ` · ${encounterLabel}` : ""}
          </p>
        </div>
        <div className="button-row">
          <form onSubmit={(event) => void handleGenerate(event)}>
            <button type="submit" disabled={generate.loading || view.kind === "generating"}>
              {view.kind === "generating" ? "Generating…" : "Generate summary"}
            </button>
          </form>
          {summaries.length > 1 && (
            <button
              type="button"
              className="secondary"
              aria-expanded={view.kind === "ready" && view.showHistory}
              onClick={() =>
                setView((current) =>
                  current.kind === "ready"
                    ? { ...current, showHistory: !current.showHistory }
                    : current
                )
              }
            >
              View previous versions ({summaries.length})
            </button>
          )}
        </div>
      </div>

      <p className="field-hint">
        Generated from this patient&apos;s recorded history. It summarizes documented
        information for your review and does not diagnose or recommend treatment.
      </p>

      {view.kind === "initial" && (
        <div>
          <h3>No summary generated yet</h3>
          <p className="muted">
            No pre-visit summary has been generated for this patient. This does not mean the
            patient has no history - generate a summary to review the recorded context.
          </p>
        </div>
      )}

      {view.kind === "generating" && (
        <p role="status" aria-live="polite" className="muted">
          Preparing the pre-visit context…
        </p>
      )}

      {view.kind === "failed" && (
        <div>
          {/* Read the error at render time: the closure in handleGenerate still
              holds the value from before the request, which dropped the
              backend's message (AUD-030). */}
          <ErrorBanner message={generate.error ?? view.message} />
          <p className="muted">
            No summary is shown, and nothing below should be read as generated content. If the
            request timed out, a summary may still have been saved: reload the page to check
            before generating again.
          </p>
        </div>
      )}

      {selected && (
        <>
          <GenerationStatusPanel summary={selected} />

          {view.kind === "ready" && view.showHistory && (
            <SummaryVersionHistory
              summaries={summaries}
              currentId={selected.id}
              onSelect={(summary) => setView({ kind: "ready", summary, showHistory: true })}
            />
          )}

          <SummaryNarrative summary={selected} />
          <ClinicalContext summary={selected} />
        </>
      )}
    </section>
  );
}

function GenerationStatusPanel({ summary }: { summary: PreVisitSummary }) {
  const status = summary.payload.generation_status;
  return (
    <div>
      <h3>Generation status</h3>
      <p>
        <span className="badge">{GENERATION_STATUS_LABEL[status]}</span>{" "}
        <span className="muted">
          Summary v{summary.version} · Generated {formatDateTime(summary.created_at)}
        </span>
      </p>
      {status === "degraded" && (
        <p className="field-hint">
          The AI narrative could not be produced. The retrieved patient history and evidence are
          shown below - review the source information directly.
        </p>
      )}
      {hasTruncatedEvidence(summary.payload.history_bounds) && (
        <p className="field-hint">
          Some evidence was omitted because the context limit was reached.
        </p>
      )}
    </div>
  );
}

function SummaryVersionHistory({
  summaries,
  currentId,
  onSelect,
}: {
  summaries: PreVisitSummary[];
  currentId: string;
  onSelect: (summary: PreVisitSummary) => void;
}) {
  return (
    <details>
      <summary>Previous versions</summary>
      <p className="field-hint">
        Summaries are immutable. Generating again creates a new version; earlier versions are
        never edited or removed.
      </p>
      <ul>
        {summaries.map((summary) => (
          <li key={summary.id}>
            <button
              type="button"
              className={summary.id === currentId ? "secondary selected" : "secondary"}
              aria-current={summary.id === currentId ? "true" : undefined}
              onClick={() => onSelect(summary)}
            >
              v{summary.version} · {formatDateTime(summary.created_at)}
            </button>
          </li>
        ))}
      </ul>
    </details>
  );
}

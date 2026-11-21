"use client";

import { clientFetch } from "@/lib/client-transport";
import { IdempotentSubmitter, jsonSubmissionFingerprint } from "@/lib/idempotent-submission";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { Button } from "@/components/ui/Button";

interface WorkflowActionPanelProps {
  workflowId: string;
  /** Exact backend rule: only the assigned doctor may execute actions. */
  canExecute: boolean;
}

type ActionResult = {
  id: string;
  status: string;
  action_type: string;
  resource_type?: string | null;
  resource_id?: string | null;
  error_code?: string | null;
  error_message?: string | null;
};

/**
 * Visible console for the real Workflow Action API
 * (`POST /api/v1/workflows/{id}/actions`).
 *
 * Approving a documentation draft does not run this. The LangGraph
 * workflow-action node stays a no-write mock; clinicians must submit an
 * explicit action here after approval.
 */
export function WorkflowActionPanel({ workflowId, canExecute }: WorkflowActionPanelProps) {
  const router = useRouter();
  const [submitter] = useState(() => new IdempotentSubmitter());
  const [title, setTitle] = useState("Synthetic follow-up task");
  const [description, setDescription] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [last, setLast] = useState<ActionResult | null>(null);

  if (!canExecute) {
    return (
      <div className="rail-group" aria-label="Workflow actions">
        <span className="rail-label">Post-approval actions</span>
        <p className="field-hint">
          Only the assigned doctor can run workflow actions. Approving a draft does not create
          appointments, tasks, or messages by itself.
        </p>
      </div>
    );
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (pending || submitter.busy) return;
    setPending(true);
    setError(null);
    const path = `/api/workflows/${workflowId}/actions`;
    const payload = {
      action_type: "create_patient_task",
      title: title.trim(),
      description: description.trim(),
    };
    const result = await submitter.submit<ActionResult>(
      {
        fingerprint: jsonSubmissionFingerprint("POST", path, { payload }),
      },
      (idempotencyKey) =>
        clientFetch(path, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": idempotencyKey,
          },
          body: JSON.stringify(payload),
        }),
      () => "The workflow action could not be executed."
    );
    setPending(false);
    if (result.kind !== "success") {
      if (result.kind === "failure") {
        setError(result.message);
      }
      return;
    }
    setLast(result.data);
    router.refresh();
  }

  return (
    <div className="rail-group" aria-label="Workflow actions">
      <span className="rail-label">Post-approval actions</span>
      <p className="field-hint">
        Runs the authorized Workflow Action API. The graph&apos;s mock node never writes clinical
        rows.
      </p>
      <form className="stack-form" onSubmit={onSubmit}>
        <label className="field">
          <span className="field-label">Patient task title</span>
          <input
            className="input"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            required
            maxLength={200}
            disabled={pending}
          />
        </label>
        <label className="field">
          <span className="field-label">Description (optional)</span>
          <textarea
            className="input"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            maxLength={4000}
            rows={3}
            disabled={pending}
          />
        </label>
        <Button type="submit" disabled={pending || !title.trim()}>
          {pending ? "Creating task…" : "Create patient task"}
        </Button>
      </form>
      {error && <ErrorBanner message={error} />}
      {last && (
        <p className="field-hint" role="status">
          Last action: {last.action_type} → {last.status}
          {last.resource_id ? ` (${last.resource_type} ${last.resource_id.slice(0, 8)}…)` : ""}
          {last.error_code ? ` · ${last.error_code}` : ""}
        </p>
      )}
    </div>
  );
}

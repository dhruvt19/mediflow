"use client";

import { clientFetch } from "@/lib/client-transport";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { Button } from "@/components/ui/Button";
import { IdempotentSubmitter, jsonSubmissionFingerprint } from "@/lib/idempotent-submission";
import type { Workflow } from "@/lib/types";

interface WorkflowReviewActionsProps {
  workflowId: string;
  /**
   * Exact backend rule (mirrored, not guessed):
   * - `canDecide` (approve / reject-and-regenerate) — only the doctor
   *   assigned to the workflow's encounter
   *   (`WorkflowApproveNotAllowedError` / `WorkflowRegenerateNotAllowedError`).
   * - `canReject` (reject and terminate) — any user who can see the
   *   workflow (admin or the assigned doctor).
   */
  canDecide: boolean;
  canReject: boolean;
  regenerationAttempt: number;
  maxRegenerationAttempts: number;
  regenerationLimitReached: boolean;
}

type PendingAction = "approve" | "reject" | "regenerate" | null;

/**
 * The human-review decision console for an AI-generated draft.
 *
 * A second click while a decision is in flight is ignored synchronously
 * (before the network round-trip). A retry of the same decision after an
 * unconfirmed outcome reuses its Idempotency-Key, so the backend replays it
 * rather than applying it again - this matters for reject-and-regenerate,
 * which leaves the review interrupt open. The backend additionally
 * serializes concurrent resumes with a Postgres advisory lock and rejects
 * the loser with 409, which surfaces here as a plain error message.
 */
export function WorkflowReviewActions({
  workflowId,
  canDecide,
  canReject,
  regenerationAttempt,
  maxRegenerationAttempts,
  regenerationLimitReached,
}: WorkflowReviewActionsProps) {
  const router = useRouter();
  const [submitter] = useState(() => new IdempotentSubmitter());
  const [pending, setPending] = useState<PendingAction>(null);
  const [error, setError] = useState<string | null>(null);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [reason, setReason] = useState("");

  const canRegenerate = canDecide && !regenerationLimitReached;

  async function resume(payload: {
    decision: "approve" | "reject";
    rejection_reason?: string;
    regenerate?: boolean;
  }): Promise<boolean> {
    const path = `/api/workflows/${workflowId}/resume`;
    // The server checks the reviewed round under its workflow lock, including
    // when a stale request arrives with a fresh key after navigation/reload.
    const requestPayload = { ...payload, expected_regeneration_attempt: regenerationAttempt };
    const identity = {
      fingerprint: jsonSubmissionFingerprint("POST", path, {
        payload: requestPayload,
        review_round: regenerationAttempt,
      }),
    };
    const result = await submitter.submit<Workflow>(
      identity,
      (idempotencyKey) =>
        clientFetch(path, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": idempotencyKey,
          },
          body: JSON.stringify(requestPayload),
        }),
      () => "The decision could not be applied."
    );
    if (result.kind === "failure") setError(result.message);
    return result.kind === "success";
  }

  async function handleApprove() {
    if (pending || submitter.busy) return;
    setPending("approve");
    setError(null);
    const ok = await resume({ decision: "approve" });
    setPending(null);
    if (ok) router.refresh();
  }

  async function submitDecision(regenerate: boolean) {
    if (pending || submitter.busy) return;
    const trimmed = reason.trim();
    if (!trimmed) {
      // The backend requires a non-empty reason on both reject paths;
      // the native `required` attribute only covers the form submit button.
      setError("A rejection reason is required.");
      return;
    }
    setPending(regenerate ? "regenerate" : "reject");
    setError(null);
    const ok = await resume({
      decision: "reject",
      rejection_reason: trimmed,
      regenerate,
    });
    setPending(null);
    if (ok) {
      setRejectOpen(false);
      setReason("");
      router.refresh();
    }
  }

  function handleReject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submitDecision(false);
  }

  return (
    <div className="rail-group">
      <span className="rail-label">Review decision</span>

      {!rejectOpen && (
        <>
          {canDecide && (
            <Button onClick={handleApprove} disabled={pending !== null}>
              {pending === "approve" ? "Approving…" : "Approve draft"}
            </Button>
          )}
          {(canReject || canRegenerate) && (
            <Button
              variant="secondary"
              onClick={() => setRejectOpen(true)}
              disabled={pending !== null}
            >
              Reject…
            </Button>
          )}
        </>
      )}

      {rejectOpen && (
        <form className="form" onSubmit={handleReject}>
          <label>
            Rejection reason
            <textarea
              required
              rows={3}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="Why this draft is not acceptable"
            />
          </label>
          <div className="button-row">
            {canReject && (
              <Button type="submit" variant="danger" disabled={pending !== null}>
                {pending === "reject" ? "Rejecting…" : "Reject draft"}
              </Button>
            )}
            {canRegenerate && (
              <Button
                variant="secondary"
                disabled={pending !== null}
                onClick={() => void submitDecision(true)}
              >
                {pending === "regenerate" ? "Regenerating…" : "Reject & regenerate"}
              </Button>
            )}
            <Button
              variant="ghost"
              disabled={pending !== null}
              onClick={() => {
                setRejectOpen(false);
                setReason("");
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}

      <p className="field-hint">
        Regeneration attempt {regenerationAttempt} of {maxRegenerationAttempts}
        {regenerationLimitReached && " — limit reached; reject or edit manually."}
      </p>

      <ErrorBanner message={error} />
    </div>
  );
}

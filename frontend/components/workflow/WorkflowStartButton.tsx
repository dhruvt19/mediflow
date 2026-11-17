"use client";

import { clientFetch } from "@/lib/client-transport";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { Button } from "@/components/ui/Button";
import { IdempotentSubmitter, jsonSubmissionFingerprint } from "@/lib/idempotent-submission";
import type { Workflow } from "@/lib/types";

/**
 * Starts the orchestration workflow for an encounter (records retrieval →
 * knowledge → AI documentation draft → human review).
 *
 * Rule 46: a second click while a start is in flight is ignored
 * synchronously, before any network round-trip. A retry after an unconfirmed
 * outcome reuses the same Idempotency-Key, so the backend replays the original
 * start instead of running it again (it also enforces one workflow per
 * encounter with a 409).
 */
export function WorkflowStartButton({ encounterId }: { encounterId: string }) {
  const router = useRouter();
  const [submitter] = useState(() => new IdempotentSubmitter());
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleStart() {
    if (loading || submitter.busy) return;
    const path = "/api/workflows";
    const payload = { encounter_id: encounterId };
    const pendingResult = submitter.submit<Workflow>(
      { fingerprint: jsonSubmissionFingerprint("POST", path, payload) },
      (idempotencyKey) =>
        clientFetch(path, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": idempotencyKey,
          },
          body: JSON.stringify(payload),
        }),
      () => "Failed to start the workflow."
    );
    setLoading(true);
    setError(null);
    const result = await pendingResult;
    setLoading(false);
    if (result.kind === "success") {
      router.refresh();
    } else if (result.kind === "failure") {
      setError(result.message);
    }
  }

  return (
    <div>
      <Button onClick={handleStart} disabled={loading}>
        {loading ? "Generating draft…" : "Generate AI draft"}
      </Button>
      <ErrorBanner message={error} />
    </div>
  );
}

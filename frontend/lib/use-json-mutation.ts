"use client";

import { clientFetch } from "@/lib/client-transport";

import { useState } from "react";

import { IdempotentSubmitter, jsonSubmissionFingerprint } from "@/lib/idempotent-submission";

/**
 * Shared client-side hook for the mutation forms/buttons across the
 * Phase 2 workflow (create patient, transition a document, etc.). Every
 * caller posts JSON to one of this app's own proxy Route Handlers (never
 * directly to the backend — the browser doesn't have the session token),
 * and sends one `Idempotency-Key` per logical submission so a doubled
 * click/retry can't create a duplicate side effect (Phase 2 spec Section 18).
 *
 * Key reuse, retry and in-flight rules are defined by `IdempotentSubmitter`.
 * A call made while another submission from this hook is in flight never
 * sends a second request or changes `loading`/`error`: an identical one
 * resolves with the shared result, a different one returns `null`.
 */
export function useJsonMutation<TResponse>() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitter] = useState(() => new IdempotentSubmitter());

  async function mutate(
    path: string,
    method: "POST" | "PATCH" | "DELETE",
    body: unknown
  ): Promise<TResponse | null> {
    const joining = submitter.busy;
    if (!joining) {
      setLoading(true);
      setError(null);
    }
    try {
      const result = await submitter.submit<TResponse>(
        { fingerprint: jsonSubmissionFingerprint(method, path, body) },
        (idempotencyKey) =>
          clientFetch(path, {
            method,
            headers: {
              "Content-Type": "application/json",
              "Idempotency-Key": idempotencyKey,
            },
            body: JSON.stringify(body),
          }),
        (status) => `Request failed with status ${status}.`
      );
      if (result.kind === "success") return result.data;
      if (result.kind === "failure" && !joining) setError(result.message);
      return null;
    } finally {
      if (!joining) setLoading(false);
    }
  }

  return { mutate, loading, error, setError };
}

"use client";

import { clientFetch } from "@/lib/client-transport";

import { useState } from "react";

import { IdempotentSubmitter, uploadSubmissionIdentity } from "@/lib/idempotent-submission";

/**
 * Client-side hook for uploads (patient file attachments), mirroring
 * `useJsonMutation`'s interface but posting `FormData` rather than JSON.
 *
 * The body must not be stringified and `Content-Type` must not be set: the
 * browser writes its own multipart boundary alongside the body. One
 * `Idempotency-Key` is sent per logical submission for the same reason
 * `useJsonMutation` sends one — a doubled click or a retry after a lost
 * response on "Upload" must not store two copies of the same file (Phase 2
 * spec Section 18).
 *
 * Key reuse, retry and in-flight rules are defined by `IdempotentSubmitter`.
 * A retry is recognized when the form has the same fields in the same order
 * and each file has the same bytes (SHA-256), size and MIME type. Hashing is
 * asynchronous, but the in-flight slot is taken before it starts.
 */
export function useUploadMutation<TResponse>() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitter] = useState(() => new IdempotentSubmitter());

  async function upload(path: string, form: FormData): Promise<TResponse | null> {
    const joining = submitter.busy;
    if (!joining) {
      setLoading(true);
      setError(null);
    }
    try {
      const result = await submitter.submit<TResponse>(
        uploadSubmissionIdentity(path, form),
        (idempotencyKey) =>
          clientFetch(path, {
            method: "POST",
            headers: { "Idempotency-Key": idempotencyKey },
            body: form,
          }),
        (status) => `Upload failed with status ${status}.`
      );
      if (result.kind === "success") return result.data;
      if (result.kind === "failure" && !joining) setError(result.message);
      return null;
    } finally {
      if (!joining) setLoading(false);
    }
  }

  return { upload, loading, error };
}

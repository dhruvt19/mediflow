"use client";

import { useState } from "react";

import type { ApiErrorBody } from "@/lib/types";

/**
 * Client-side hook for uploads (patient file attachments), mirroring
 * `useJsonMutation`'s interface but posting `FormData` rather than JSON.
 *
 * The body must not be stringified and `Content-Type` must not be set: the
 * browser writes its own multipart boundary alongside the body. A fresh
 * `Idempotency-Key` is sent per logical submission for the same reason
 * `useJsonMutation` sends one — a doubled click on "Upload" must not store two
 * copies of the same file (Phase 2 spec Section 18).
 */
export function useUploadMutation<TResponse>() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function upload(path: string, form: FormData): Promise<TResponse | null> {
    setLoading(true);
    setError(null);
    try {
      const idempotencyKey =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;

      const response = await fetch(path, {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: form,
      });
      const responseBody = await response.json().catch(() => null);

      if (!response.ok) {
        const errorBody = responseBody as ApiErrorBody | null;
        setError(errorBody?.message ?? `Upload failed with status ${response.status}.`);
        return null;
      }

      return responseBody as TResponse;
    } catch {
      setError("Network error. Please check your connection and try again.");
      return null;
    } finally {
      setLoading(false);
    }
  }

  return { upload, loading, error };
}

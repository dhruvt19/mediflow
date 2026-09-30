"use client";

import { useState } from "react";

import type { ApiErrorBody } from "@/lib/types";

/**
 * Shared client-side hook for the mutation forms/buttons across the
 * Phase 2 workflow (create patient, transition a document, etc.). Every
 * caller posts JSON to one of this app's own proxy Route Handlers (never
 * directly to the backend — the browser doesn't have the session token),
 * and always sends a fresh `Idempotency-Key` per logical submission so a
 * doubled click/retry can't create a duplicate side effect (Phase 2 spec
 * Section 18).
 */
export function useJsonMutation<TResponse>() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function mutate(
    path: string,
    method: "POST" | "PATCH" | "DELETE",
    body: unknown
  ): Promise<TResponse | null> {
    setLoading(true);
    setError(null);
    try {
      const idempotencyKey =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;

      const response = await fetch(path, {
        method,
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": idempotencyKey,
        },
        body: JSON.stringify(body),
      });
      const responseBody = await response.json().catch(() => null);

      if (!response.ok) {
        const errorBody = responseBody as ApiErrorBody | null;
        setError(errorBody?.message ?? `Request failed with status ${response.status}.`);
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

  return { mutate, loading, error, setError };
}

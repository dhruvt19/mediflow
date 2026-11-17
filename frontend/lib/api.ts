/**
 * Server-only helper for Server Components to read data directly from the
 * FastAPI backend, attaching the signed-in user's session token. Mirrors
 * `getCurrentUser` in `lib/session.ts` (Phase 1 pattern) — the backend
 * remains the sole enforcer of authentication/authorization; this helper
 * only relays whatever the backend decided.
 *
 * Mutations (POST/PATCH) go through client-side proxy Route Handlers
 * instead (see `lib/api-proxy.ts`), because they are triggered by client
 * component event handlers (form submits, button clicks), not by
 * server-side rendering.
 */

import "server-only";

import { backendFetch, readBackendJson } from "@/lib/backend";
import { getSessionToken } from "@/lib/session";
import { BackendTransportError } from "@/lib/transport-errors";
import type { ApiErrorBody } from "@/lib/types";

export interface ApiResult<T> {
  ok: boolean;
  status: number;
  data: T | null;
  error: ApiErrorBody | null;
}

function buildQueryString(params?: Record<string, string | number | undefined>): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.toString();
  return query ? `?${query}` : "";
}

export async function apiGet<T>(
  path: string,
  params?: Record<string, string | number | undefined>
): Promise<ApiResult<T>> {
  const token = await getSessionToken();
  if (!token) {
    return {
      ok: false,
      status: 401,
      data: null,
      error: {
        error_code: "not_authenticated",
        message: "Authentication is required.",
        correlation_id: "frontend",
      },
    };
  }

  try {
    const response = await backendFetch(`${path}${buildQueryString(params)}`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });

    const body = await readBackendJson(response);
    if (body === null || typeof body !== "object") throw new BackendTransportError("invalid_response");

    if (!response.ok) {
      return {
        ok: false,
        status: response.status,
        data: null,
        error: (body as ApiErrorBody) ?? {
          error_code: "unknown_error",
          message: "The request failed.",
          correlation_id: "frontend",
        },
      };
    }

    return { ok: true, status: response.status, data: body as T, error: null };
  } catch (error) {
    if (!(error instanceof BackendTransportError)) throw error;
    return { ok: false, status: error.status, data: null, error: error.body() };
  }
}

/** Server transport with a deadline that remains active through body reads. */
import { BackendTransportError } from "@/lib/transport-errors";

import { boundedFetch } from "./request-transport";

const BACKEND_API_URL = process.env.BACKEND_API_URL ?? "http://localhost:8000";
export type RequestClass = "read" | "mutation" | "upload" | "download";

function deadlineMs(kind: RequestClass): number {
  const defaults = { read: 15_000, mutation: 240_000, upload: 240_000, download: 120_000 };
  const value = process.env[`BACKEND_${kind.toUpperCase()}_TIMEOUT_MS`];
  if (value === undefined) return defaults[kind];
  if (!/^[0-9]+$/.test(value) || Number(value) < 1 || Number(value) > 600_000) {
    throw new BackendTransportError("unavailable");
  }
  return Number(value);
}


export function backendFetch(path: string, init?: RequestInit, kind?: RequestClass): Promise<Response> {
  const category = kind ?? (["GET", "HEAD"].includes((init?.method ?? "GET").toUpperCase()) ? "read" : "mutation");
  return boundedFetch(`${BACKEND_API_URL}${path}`, init, deadlineMs(category));
}

export async function readBackendJson(response: Response): Promise<unknown> {
  try {
    const body: unknown = await response.json();
    if (!response.ok) {
      if (!body || typeof body !== "object" || Array.isArray(body)) {
        throw new BackendTransportError("invalid_response");
      }
      const error = body as Record<string, unknown>;
      if (typeof error.error_code !== "string" || typeof error.message !== "string" ||
          typeof error.correlation_id !== "string" ||
          Object.keys(error).some((key) => !["error_code", "message", "correlation_id", "details"].includes(key))) {
        throw new BackendTransportError("invalid_response");
      }
    }
    return body;
  } catch (error) {
    if (error instanceof BackendTransportError) throw error;
    throw new BackendTransportError("invalid_response");
  }
}

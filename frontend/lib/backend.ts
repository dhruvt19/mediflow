/** Server transport with a deadline that remains active through body reads. */
import { BackendTransportError } from "@/lib/transport-errors";

import { boundedFetch } from "./request-transport";

const BACKEND_API_URL = process.env.BACKEND_API_URL ?? "http://127.0.0.1:8000";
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


const MAX_FORWARDED_ENTRIES = 20;
const MAX_FORWARDED_LENGTH = 2048;
const IP_LITERAL = /^(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f.]{0,15}){2,8})$/;

/**
 * The browser client's address chain for the backend's per-client quotas (AUD-009).
 *
 * What a Next.js 16 route handler can see: no socket address API exists
 * (`request.ip` was removed in Next 15), and Next sets no `x-real-ip`. Before a
 * handler runs, the Next server sets `x-forwarded-for` to the TCP peer address
 * only when the request arrived without one. A value sent by the client or by
 * an upstream proxy is passed through unchanged; Next does not append to it.
 *
 * The BFF forwards that chain as received. It never replaces it with a value
 * of its own or drops upstream hops. The backend trusts the chain only when the
 * BFF's own socket address is in `TRAFFIC_TRUSTED_PROXIES`, and reads it from
 * the right, stopping at the first untrusted hop. Entries a client prepends are
 * therefore never believed. If untrusted clients can reach Next directly, the
 * rightmost entry is still theirs to choose. A deployment exposed that way puts
 * a reverse proxy in front of Next that sets or appends its own peer address.
 * The backend's per-account login limit applies either way.
 *
 * A missing, oversized or malformed chain is not forwarded. The backend then
 * uses the BFF's own address, as it did before this header existed.
 */
export function forwardedForHeaders(incoming: Headers): Record<string, string> {
  const chain = incoming.get("x-forwarded-for");
  if (!chain || chain.length > MAX_FORWARDED_LENGTH) return {};
  const entries = chain.split(",").map((entry) => entry.trim());
  if (entries.length > MAX_FORWARDED_ENTRIES || !entries.every((entry) => IP_LITERAL.test(entry))) {
    return {};
  }
  return { "X-Forwarded-For": entries.join(", ") };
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

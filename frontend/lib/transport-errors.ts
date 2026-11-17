/** Safe, isomorphic transport contract. Never retain raw upstream exceptions. */
import type { ApiErrorBody } from "@/lib/types";

export type TransportFailure = "timeout" | "unavailable" | "cancelled" | "interrupted" | "invalid_response";

export class BackendTransportError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(readonly kind: TransportFailure) {
    const messages = {
      timeout: "The backend request timed out. Try again later.",
      unavailable: "The backend is temporarily unavailable. Try again later.",
      cancelled: "The request was cancelled.",
      interrupted: "The backend response was interrupted. Try again later.",
      invalid_response: "The backend returned an unreadable response. Try again later.",
    };
    super(messages[kind]);
    this.name = "BackendTransportError";
    this.status = kind === "timeout" ? 504 : kind === "unavailable" ? 503 : kind === "cancelled" ? 499 : 502;
    this.code = `backend_${kind}`;
  }

  body(mutation = false): ApiErrorBody {
    return {
      error_code: this.code,
      message: this.message + (mutation
        ? " Your request may have been saved. Submit again without changes to confirm safely."
        : ""),
      correlation_id: "frontend",
      details: { source: "next_transport", outcome: mutation ? "unknown" : "unavailable" },
    };
  }
}

export function isProxyTransportFailure(body: Partial<ApiErrorBody> | null): boolean {
  return ["backend_timeout", "backend_unavailable", "backend_cancelled", "backend_interrupted", "backend_invalid_response"].includes(body?.error_code ?? "");
}

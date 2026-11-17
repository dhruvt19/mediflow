"use client";

import { boundedFetch } from "./request-transport";
import { BackendTransportError } from "./transport-errors";

/** Browser bounds include a margin beyond the Next-to-FastAPI deadline. */
export function clientFetch(url: string, init?: RequestInit, login = false): Promise<Response> {
  const raw = login ? process.env.NEXT_PUBLIC_LOGIN_TIMEOUT_MS : process.env.NEXT_PUBLIC_REQUEST_TIMEOUT_MS;
  const milliseconds = raw === undefined ? (login ? 30_000 : 300_000) : Number(raw);
  if (!Number.isInteger(milliseconds) || milliseconds < 1 || milliseconds > 900_000) {
    return Promise.reject(new BackendTransportError("unavailable"));
  }
  return boundedFetch(url, init, milliseconds);
}

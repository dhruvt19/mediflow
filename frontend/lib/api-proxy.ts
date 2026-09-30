/**
 * Shared Route Handler helper that forwards a mutating (POST/PATCH/DELETE)
 * request from a client component to the FastAPI backend, attaching the
 * session's bearer token and relaying an `Idempotency-Key` header if the
 * caller sent one (Phase 2 spec Section 18).
 *
 * This proxy performs NO business logic, validation, or authorization of
 * its own — it exists only because browser JavaScript cannot read the
 * httpOnly session cookie directly. The backend remains the sole
 * authority on everything else (Phase 2 spec Sections 16, 21, 22).
 */

import "server-only";

import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/backend";
import { getSessionToken } from "@/lib/session";

const NOT_AUTHENTICATED_BODY = {
  error_code: "not_authenticated",
  message: "Authentication is required.",
  correlation_id: "frontend",
};

export async function proxyMutation(
  request: NextRequest,
  backendPath: string,
  method: "POST" | "PATCH" | "DELETE"
): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json(NOT_AUTHENTICATED_BODY, { status: 401 });
  }

  const requestBody = await request.text();
  const idempotencyKey = request.headers.get("Idempotency-Key");

  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
  };
  if (idempotencyKey) {
    headers["Idempotency-Key"] = idempotencyKey;
  }

  const backendResponse = await backendFetch(backendPath, {
    method,
    headers,
    body: requestBody,
    cache: "no-store",
  });

  const responseBody = await backendResponse.text();
  return new NextResponse(responseBody, {
    status: backendResponse.status,
    headers: { "Content-Type": "application/json" },
  });
}

/**
 * Read-only counterpart of `proxyMutation`. Forwards a GET to the backend
 * with the session's bearer token. Performs no business logic - the backend
 * remains the sole authority on authorization and scoping.
 */
export async function proxyQuery(
  backendPath: string,
  searchParams?: Record<string, string>
): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json(NOT_AUTHENTICATED_BODY, { status: 401 });
  }

  const query = searchParams
    ? `?${new URLSearchParams(searchParams).toString()}`
    : "";
  const backendResponse = await backendFetch(`${backendPath}${query}`, {
    method: "GET",
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });

  const responseBody = await backendResponse.text();
  return new NextResponse(responseBody, {
    status: backendResponse.status,
    headers: { "Content-Type": "application/json" },
  });
}

/**
 * Forward a multipart upload (e.g. a patient file attachment) to the backend.
 *
 * The body is re-serialized as `FormData` rather than relayed as a raw byte
 * stream because the browser's multipart boundary is regenerated per request
 * and must not be reused. `Content-Type` is deliberately left unset so `fetch`
 * writes its own boundary header alongside the body.
 */
export async function proxyUpload(
  request: NextRequest,
  backendPath: string
): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json(NOT_AUTHENTICATED_BODY, { status: 401 });
  }

  const form = await request.formData();
  const idempotencyKey = request.headers.get("Idempotency-Key");

  const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
  if (idempotencyKey) {
    headers["Idempotency-Key"] = idempotencyKey;
  }

  const backendResponse = await backendFetch(backendPath, {
    method: "POST",
    headers,
    body: form,
    cache: "no-store",
  });

  const responseBody = await backendResponse.text();
  return new NextResponse(responseBody, {
    status: backendResponse.status,
    headers: { "Content-Type": "application/json" },
  });
}

/**
 * Forward a GET and relay the response body as-is, so binary payloads (file
 * downloads) survive the hop intact. The backend's `Content-Type` and
 * `Content-Disposition` are passed through unchanged: it, not this proxy,
 * decides how the payload should be named and served.
 */
export async function proxyBinaryGet(backendPath: string): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json(NOT_AUTHENTICATED_BODY, { status: 401 });
  }

  const backendResponse = await backendFetch(backendPath, {
    method: "GET",
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });

  const headers = new Headers();
  for (const name of ["content-type", "content-disposition", "content-length"]) {
    const value = backendResponse.headers.get(name);
    if (value) headers.set(name, value);
  }

  return new NextResponse(backendResponse.body, {
    status: backendResponse.status,
    headers,
  });
}

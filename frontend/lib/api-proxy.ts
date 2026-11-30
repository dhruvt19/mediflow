/** Server-only transport boundary; FastAPI retains authorization and business rules. */
import "server-only";

import { NextRequest, NextResponse } from "next/server";
import { backendFetch, forwardedForHeaders, readBackendJson, type RequestClass } from "@/lib/backend";
import { getSessionToken } from "@/lib/session";
import { BackendTransportError } from "@/lib/transport-errors";

const NOT_AUTHENTICATED_BODY = {
  error_code: "not_authenticated", message: "Authentication is required.",
  correlation_id: "frontend", details: null,
};

export function quotaResponseHeaders(response: Response): Record<string, string> {
  const result: Record<string, string> = {};
  for (const name of ["Retry-After", "Cache-Control"]) {
    const value = response.headers.get(name);
    if (value) result[name] = value;
  }
  if (result["Retry-After"]) result["Cache-Control"] = "no-store";
  return result;
}

export function transportFailureResponse(error: unknown, mutation = false): NextResponse {
  if (!(error instanceof BackendTransportError)) throw error;
  return NextResponse.json(error.body(mutation), {
    status: error.status, headers: { "Cache-Control": "no-store" },
  });
}

async function jsonProxy(path: string, init: RequestInit, kind?: RequestClass): Promise<NextResponse> {
  const mutation = !["GET", "HEAD"].includes(init.method ?? "GET");
  try {
    const response = await backendFetch(path, init, kind);
    const body = await readBackendJson(response);
    if (body === null || typeof body !== "object") throw new BackendTransportError("invalid_response");
    return NextResponse.json(body, { status: response.status, headers: quotaResponseHeaders(response) });
  } catch (error) {
    return transportFailureResponse(error, mutation);
  }
}

export async function proxyMutation(
  request: NextRequest, backendPath: string, method: "POST" | "PATCH" | "DELETE"
): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) return NextResponse.json(NOT_AUTHENTICATED_BODY, { status: 401 });
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...forwardedForHeaders(request.headers),
  };
  const key = request.headers.get("Idempotency-Key");
  if (key) headers["Idempotency-Key"] = key;
  let body: string;
  try { body = await request.text(); }
  catch { return transportFailureResponse(new BackendTransportError("cancelled"), true); }
  return jsonProxy(backendPath, { method, headers, body, signal: request.signal, cache: "no-store" });
}

export async function proxyQuery(
  backendPath: string, searchParams?: Record<string, string>, signal?: AbortSignal
): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) return NextResponse.json(NOT_AUTHENTICATED_BODY, { status: 401 });
  const query = searchParams ? `?${new URLSearchParams(searchParams).toString()}` : "";
  return jsonProxy(`${backendPath}${query}`, {
    method: "GET", headers: { Authorization: `Bearer ${token}` }, signal, cache: "no-store",
  });
}

export async function proxyUpload(request: NextRequest, backendPath: string): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) return NextResponse.json(NOT_AUTHENTICATED_BODY, { status: 401 });
  const headers: Record<string, string> = { Authorization: `Bearer ${token}`, ...forwardedForHeaders(request.headers) };
  const key = request.headers.get("Idempotency-Key");
  if (key) headers["Idempotency-Key"] = key;
  let form: FormData;
  try { form = await request.formData(); }
  catch { return transportFailureResponse(new BackendTransportError("cancelled"), true); }
  return jsonProxy(backendPath, {
    method: "POST", headers, body: form, signal: request.signal, cache: "no-store",
  }, "upload");
}

export async function proxyBinaryGet(backendPath: string, signal?: AbortSignal): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) return NextResponse.json(NOT_AUTHENTICATED_BODY, { status: 401 });
  try {
    const response = await backendFetch(backendPath, {
      method: "GET", headers: { Authorization: `Bearer ${token}` }, signal, cache: "no-store",
    }, "download");
    if (!response.ok) {
      const body = await readBackendJson(response);
      return NextResponse.json(body, { status: response.status, headers: quotaResponseHeaders(response) });
    }
    const headers = new Headers(quotaResponseHeaders(response));
    for (const name of ["content-type", "content-disposition"]) {
      const value = response.headers.get(name);
      if (value) headers.set(name, value);
    }
    // Fetch decodes compressed bodies: their original length is no longer valid.
    if (!response.headers.has("content-encoding") && response.headers.has("content-length")) {
      headers.set("Content-Length", response.headers.get("content-length")!);
    }
    // Once started, failures error this stream; never append JSON to an attachment.
    return new NextResponse(response.body, { status: response.status, headers });
  } catch (error) {
    return transportFailureResponse(error);
  }
}

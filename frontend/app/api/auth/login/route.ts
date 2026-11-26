import { NextRequest, NextResponse } from "next/server";

import { backendFetch, forwardedForHeaders, readBackendJson } from "@/lib/backend";
import { SESSION_COOKIE_NAME } from "@/lib/constants";
import { BackendTransportError } from "@/lib/transport-errors";
import { transportFailureResponse, quotaResponseHeaders } from "@/lib/api-proxy";

const SESSION_MAX_AGE_SECONDS = 60 * 30; // matches the backend's default access-token lifetime

export async function POST(request: NextRequest): Promise<NextResponse> {
  const payload = await request.json().catch(() => null);
  const email = typeof payload?.email === "string" ? payload.email : undefined;
  const password = typeof payload?.password === "string" ? payload.password : undefined;

  if (!email || !password) {
    return NextResponse.json(
      {
        error_code: "validation_error",
        message: "Email and password are required.",
        correlation_id: "frontend",
      },
      { status: 422 }
    );
  }

  const form = new URLSearchParams();
  form.set("username", email);
  form.set("password", password);

  try {
    const backendResponse = await backendFetch("/api/v1/auth/login", {
      method: "POST",
      // The browser's address lets the API throttle each client separately (AUD-009).
      headers: { "Content-Type": "application/x-www-form-urlencoded", ...forwardedForHeaders(request.headers) },
      body: form.toString(),
      signal: request.signal,
      cache: "no-store",
    }, "read");

    const body = await readBackendJson(backendResponse) as Record<string, unknown> | null;
    if (!body || typeof body !== "object") throw new BackendTransportError("invalid_response");

    if (!backendResponse.ok) {
      return NextResponse.json(body, {
        status: backendResponse.status,
        headers: quotaResponseHeaders(backendResponse),
      });
    }

    if (typeof body.access_token !== "string" || !body.access_token) throw new BackendTransportError("invalid_response");
    const response = NextResponse.json({ ok: true });
    response.cookies.set(SESSION_COOKIE_NAME, body.access_token, {
      httpOnly: true,
      sameSite: "lax",
      secure: process.env.NODE_ENV === "production",
      path: "/",
      maxAge: SESSION_MAX_AGE_SECONDS,
    });
    return response;
  } catch (error) {
    return transportFailureResponse(error);
  }
}

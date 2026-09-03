import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/backend";
import { SESSION_COOKIE_NAME } from "@/lib/constants";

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

  const backendResponse = await backendFetch("/api/v1/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form.toString(),
  });

  const body = await backendResponse.json();

  if (!backendResponse.ok) {
    return NextResponse.json(body, { status: backendResponse.status });
  }

  const response = NextResponse.json({ ok: true });
  response.cookies.set(SESSION_COOKIE_NAME, body.access_token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: SESSION_MAX_AGE_SECONDS,
  });
  return response;
}

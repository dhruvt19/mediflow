import "server-only";

import { NextResponse } from "next/server";

import { backendFetch } from "@/lib/backend";
import { getSessionToken } from "@/lib/session";

/**
 * Forward a GET request to a role-protected backend endpoint, attaching the
 * session token as a bearer token. The backend remains the sole enforcer
 * of authentication/authorization (401/403) — this proxy just relays its
 * decision so both role-specific route handlers don't duplicate this
 * plumbing.
 */
export async function proxyProtectedGet(backendPath: string): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json(
      {
        error_code: "not_authenticated",
        message: "Authentication is required.",
        correlation_id: "frontend",
      },
      { status: 401 }
    );
  }

  const backendResponse = await backendFetch(backendPath, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  const body = await backendResponse.json();
  return NextResponse.json(body, { status: backendResponse.status });
}

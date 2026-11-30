import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/backend";
import { SESSION_COOKIE_NAME } from "@/lib/constants";

/**
 * Sign out (AUD-041): revoke the access token on the backend, then clear the
 * session cookie. Clearing the cookie alone left the token itself valid until
 * it expired. The cookie is cleared even if the backend cannot be reached, so
 * the browser is always signed out; the token then simply expires on its own.
 */
export async function POST(request: NextRequest): Promise<NextResponse> {
  const token = request.cookies.get(SESSION_COOKIE_NAME)?.value;
  let revoked = false;
  if (token) {
    try {
      const result = await backendFetch("/api/v1/auth/logout", {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        cache: "no-store",
      });
      revoked = result.ok;
    } catch {
      revoked = false;
    }
  }
  const response = NextResponse.json({ ok: true, revoked });
  response.cookies.delete(SESSION_COOKIE_NAME);
  return response;
}

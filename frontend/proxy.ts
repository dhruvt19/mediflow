/**
 * Request gate for the whole frontend (runs before every page and BFF route).
 *
 * 1. **Cross-site request protection (AUD-017).** A state-changing `/api/*`
 *    request that does not come from this application's own pages is refused
 *    with 403 before it reaches a route handler (see `lib/security/origin.ts`).
 * 2. **Route guard.** A UX convenience only: protected pages redirect to
 *    `/login` when no session cookie is present. It does NOT re-implement
 *    authentication/authorization; the backend is the sole authority on
 *    whether a token is valid and what role it carries.
 * 3. **Content-Security-Policy (AUD-017).** Every page gets a policy with a
 *    fresh nonce; Next.js applies the nonce to its own scripts because the
 *    policy is also set on the forwarded request.
 *
 * Static security headers (nosniff, frame denial, referrer policy, ...) are
 * set for every response in `next.config.mjs`.
 *
 * Named `proxy.ts` (Next.js 16+ convention, formerly `middleware.ts`).
 */

import { NextRequest, NextResponse } from "next/server";

import { PROTECTED_ROUTE_PREFIXES, SESSION_COOKIE_NAME } from "@/lib/constants";
import { buildContentSecurityPolicy, createNonce } from "@/lib/security/csp";
import { addressedOrigin, checkMutationOrigin, parseAllowedOrigins } from "@/lib/security/origin";
import { HSTS_HEADER } from "@/lib/security/static-headers.mjs";

const ALLOWED_ORIGINS = parseAllowedOrigins(process.env.MEDIFLOW_ALLOWED_ORIGINS);

function rejectCrossSite(reason: string): NextResponse {
  return NextResponse.json(
    {
      error_code: "cross_site_request_rejected",
      message: "This request did not come from a MediFlow page and was refused.",
      reason,
    },
    { status: 403, headers: { "Cache-Control": "no-store" } }
  );
}

function isHttps(request: NextRequest): boolean {
  const forwarded = request.headers.get("x-forwarded-proto")?.split(",")[0]?.trim();
  return (forwarded ?? request.nextUrl.protocol.replace(":", "")) === "https";
}

export function proxy(request: NextRequest): NextResponse {
  const { pathname } = request.nextUrl;

  if (pathname.startsWith("/api/")) {
    const verdict = checkMutationOrigin({
      method: request.method,
      headers: request.headers,
      requestOrigin: addressedOrigin(request.headers, request.nextUrl.origin),
      allowedOrigins: ALLOWED_ORIGINS,
    });
    return verdict.allowed ? NextResponse.next() : rejectCrossSite(verdict.reason);
  }

  const isProtected = PROTECTED_ROUTE_PREFIXES.some((prefix) => pathname.startsWith(prefix));
  if (isProtected && !request.cookies.get(SESSION_COOKIE_NAME)?.value) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("from", pathname);
    return NextResponse.redirect(loginUrl);
  }

  const nonce = createNonce();
  const policy = buildContentSecurityPolicy(nonce, {
    development: process.env.NODE_ENV === "development",
  });
  const forwarded = new Headers(request.headers);
  forwarded.set("x-nonce", nonce);
  forwarded.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers: forwarded } });
  response.headers.set("Content-Security-Policy", policy);
  if (isHttps(request)) response.headers.set(HSTS_HEADER.key, HSTS_HEADER.value);
  return response;
}

export const config = {
  // Everything except build assets, which carry no state and need no nonce.
  matcher: ["/((?!_next/static|_next/image|favicon\\.ico).*)"],
};

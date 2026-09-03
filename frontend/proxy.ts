/**
 * Route guard for protected frontend areas.
 *
 * This is a UX convenience only — it just checks whether a session cookie
 * is present and redirects to `/login` if not. It does NOT re-implement
 * authentication/authorization; the backend is the sole authority on
 * whether a token is valid and what role it carries (see
 * `app.dependencies.auth` / `app.dependencies.rbac` in the backend).
 *
 * Named `proxy.ts` (Next.js 16+ convention, formerly `middleware.ts`) and
 * runs on the Node.js runtime.
 */

import { NextRequest, NextResponse } from "next/server";

import { PROTECTED_ROUTE_PREFIXES, SESSION_COOKIE_NAME } from "@/lib/constants";

export function proxy(request: NextRequest): NextResponse {
  const isProtected = PROTECTED_ROUTE_PREFIXES.some((prefix) =>
    request.nextUrl.pathname.startsWith(prefix)
  );

  if (!isProtected) {
    return NextResponse.next();
  }

  const token = request.cookies.get(SESSION_COOKIE_NAME)?.value;
  if (!token) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("from", request.nextUrl.pathname);
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/dashboard/:path*"],
};

/**
 * Redirect responses of the single sign-on routes.
 *
 * Same-origin targets are sent as a relative `Location` (resolved by the
 * browser against the URL it requested), so a spoofed `Host` header can
 * never turn them into a redirect to another site.
 */
import "server-only";

import { NextResponse } from "next/server";

import { OIDC_FLOW_COOKIE, flowCookieOptions } from "@/lib/oidc/flow";

/** Query value the login page turns into its generic single sign-on failure message. */
export const SSO_FAILED_QUERY = "sso";

export function seeOther(location: string): NextResponse {
  return new NextResponse(null, {
    status: 303,
    headers: { Location: location, "Cache-Control": "no-store" },
  });
}

export function clearFlowCookie(response: NextResponse): NextResponse {
  response.cookies.set(OIDC_FLOW_COOKIE, "", flowCookieOptions(0));
  return response;
}

/** Back to the login page with a generic message; never says which step failed. */
export function singleSignOnFailed(): NextResponse {
  return clearFlowCookie(seeOther(`/login?error=${SSO_FAILED_QUERY}`));
}

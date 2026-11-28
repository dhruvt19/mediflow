import { NextRequest, NextResponse } from "next/server";

import { backendFetch, forwardedForHeaders, readBackendJson } from "@/lib/backend";
import { readOidcConfig } from "@/lib/oidc/config";
import { OIDC_FLOW_COOKIE, openFlow, sameSecret } from "@/lib/oidc/flow";
import { discoverProvider, redeemAuthorizationCode } from "@/lib/oidc/provider";
import { clearFlowCookie, seeOther, singleSignOnFailed } from "@/lib/oidc/responses";
import { setSessionCookie } from "@/lib/session-cookie";

const MAX_CODE_LENGTH = 2048;

/**
 * Finish single sign-on (AUD-038). The identity provider redirects the
 * browser here (a top-level GET, which the Origin check in `proxy.ts` lets
 * through as a safe method).
 *
 * 1. The signed flow cookie must be present, unexpired and unforged, and the
 *    returned `state` must equal its state. The cookie is cleared on every
 *    outcome, so one attempt completes at most once.
 * 2. The code is redeemed at the token endpoint with the PKCE verifier.
 * 3. The API verifies the ID token (signature, issuer, audience, nonce, MFA)
 *    against the nonce from the cookie and returns the session token.
 * 4. The session cookie is set exactly as password login sets it, and the
 *    browser goes to the validated return path.
 *
 * Every failure returns to the login page with one generic message.
 */
export async function GET(request: NextRequest): Promise<NextResponse> {
  const config = readOidcConfig();
  if (!config) return singleSignOnFailed();

  const flow = openFlow(request.cookies.get(OIDC_FLOW_COOKIE)?.value, config.stateSecret);
  const query = request.nextUrl.searchParams;
  const state = query.get("state");
  const code = query.get("code");
  if (!flow || query.has("error") || !state || !code || code.length > MAX_CODE_LENGTH ||
      !sameSecret(state, flow.state)) {
    return singleSignOnFailed();
  }

  try {
    const provider = await discoverProvider(config.issuer);
    const idToken = await redeemAuthorizationCode(provider, config, {
      code, verifier: flow.verifier, signal: request.signal,
    });
    const backendResponse = await backendFetch("/api/v1/auth/oidc/exchange", {
      method: "POST",
      // The browser's address lets the API throttle each client separately (AUD-009).
      headers: { "Content-Type": "application/json", ...forwardedForHeaders(request.headers) },
      body: JSON.stringify({ id_token: idToken, nonce: flow.nonce }),
      signal: request.signal,
      cache: "no-store",
    }, "read");
    const body = await readBackendJson(backendResponse) as Record<string, unknown> | null;
    if (!backendResponse.ok || !body || typeof body.access_token !== "string" || !body.access_token) {
      return singleSignOnFailed();
    }
    const response = clearFlowCookie(seeOther(flow.returnTo));
    setSessionCookie(response, body.access_token);
    return response;
  } catch {
    return singleSignOnFailed();
  }
}

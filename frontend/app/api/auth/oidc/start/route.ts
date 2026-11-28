import { NextRequest, NextResponse } from "next/server";

import { readOidcConfig } from "@/lib/oidc/config";
import { OIDC_FLOW_COOKIE, flowCookieOptions, newFlow, pkceChallenge, sealFlow } from "@/lib/oidc/flow";
import { discoverProvider } from "@/lib/oidc/provider";
import { seeOther, singleSignOnFailed } from "@/lib/oidc/responses";

/** OpenID scopes requested: identity and the verified email the API links accounts by. */
const SCOPE = "openid email";

/**
 * Start single sign-on (AUD-038): Authorization Code flow with PKCE.
 *
 * Generates state, nonce and an S256 PKCE verifier, keeps them in the signed
 * flow cookie (see `lib/oidc/flow.ts`) and sends the browser to the identity
 * provider's authorization endpoint from its discovery document. `from` is
 * kept only when it is a same-origin application path. A plain link reaches
 * this route: a top-level navigation to the identity provider needs no CSP
 * change, whereas a form submission would be blocked by `form-action 'self'`
 * once it redirects off-site.
 */
export async function GET(request: NextRequest): Promise<NextResponse> {
  const config = readOidcConfig();
  if (!config) return singleSignOnFailed();

  let authorizationEndpoint: string;
  try {
    authorizationEndpoint = (await discoverProvider(config.issuer)).authorizationEndpoint;
  } catch {
    return singleSignOnFailed();
  }

  const flow = newFlow(request.nextUrl.searchParams.get("from") ?? "");
  const authorize = new URL(authorizationEndpoint);
  const parameters: Record<string, string> = {
    response_type: "code",
    client_id: config.clientId,
    redirect_uri: config.redirectUri,
    scope: SCOPE,
    state: flow.state,
    nonce: flow.nonce,
    code_challenge: pkceChallenge(flow.verifier),
    code_challenge_method: "S256",
  };
  for (const [name, value] of Object.entries(parameters)) authorize.searchParams.set(name, value);

  const response = seeOther(authorize.toString());
  response.cookies.set(OIDC_FLOW_COOKIE, sealFlow(flow, config.stateSecret), flowCookieOptions());
  return response;
}

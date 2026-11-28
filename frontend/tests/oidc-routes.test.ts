// @vitest-environment node
/**
 * AUD-038: the BFF's single sign-on routes, with every network call mocked.
 * The identity provider and the API are stand-ins behind a stubbed `fetch`.
 */
import { createHash } from "node:crypto";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

vi.mock("server-only", () => ({}));

import { GET as callback } from "@/app/api/auth/oidc/callback/route";
import { GET as start } from "@/app/api/auth/oidc/start/route";
import { POST as passwordLogin } from "@/app/api/auth/login/route";
import { SESSION_COOKIE_NAME } from "@/lib/constants";
import { OIDC_FLOW_COOKIE, newFlow, sealFlow, type OidcFlow } from "@/lib/oidc/flow";
import { clearProviderMetadataCache } from "@/lib/oidc/provider";
import { DEFAULT_RETURN_PATH, safeReturnPath } from "@/lib/oidc/return-path";

const ORIGIN = "http://127.0.0.1:3000";
const ISSUER = "https://idp.test.example/pool";
const AUTHORIZE = "https://login.idp.test.example/oauth2/authorize";
const TOKEN = "https://login.idp.test.example/oauth2/token";
const DISCOVERY_URL = `${ISSUER}/.well-known/openid-configuration`;
const BACKEND = "http://127.0.0.1:8000";
const EXCHANGE = `${BACKEND}/api/v1/auth/oidc/exchange`;
const STATE_SECRET = "synthetic-state-secret-for-tests-0123456789";
const ID_TOKEN = "eyJhbGciOiJSUzI1NiJ9.synthetic-payload.synthetic-signature";
const SESSION_TOKEN = "synthetic-mediflow-session-token";
const FAILED = "/login?error=sso";

interface Call { url: string; init: RequestInit }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

let calls: Call[];
let discovery: Record<string, unknown>;
let tokenResponse: () => Response;
let backendResponse: () => Response;

function installFetch(): void {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input);
    calls.push({ url, init });
    if (url === DISCOVERY_URL) return json(discovery);
    if (url === TOKEN) return tokenResponse();
    if (url === EXCHANGE || url === `${BACKEND}/api/v1/auth/login`) return backendResponse();
    throw new TypeError(`unexpected request to ${url}`);
  }));
}

function configure(): void {
  vi.stubEnv("OIDC_ISSUER", ISSUER);
  vi.stubEnv("OIDC_CLIENT_ID", "mediflow-bff");
  vi.stubEnv("OIDC_CLIENT_SECRET", "synthetic-client-secret");
  vi.stubEnv("OIDC_REDIRECT_URI", `${ORIGIN}/api/auth/oidc/callback`);
  vi.stubEnv("OIDC_STATE_SECRET", STATE_SECRET);
}

beforeEach(() => {
  clearProviderMetadataCache();
  discovery = {
    issuer: ISSUER,
    authorization_endpoint: AUTHORIZE,
    token_endpoint: TOKEN,
    response_types_supported: ["code"],
    code_challenge_methods_supported: ["S256"],
    token_endpoint_auth_methods_supported: ["client_secret_basic", "client_secret_post"],
  };
  tokenResponse = () => json({ id_token: ID_TOKEN, access_token: "idp-access-token", token_type: "Bearer" });
  backendResponse = () => json({ access_token: SESSION_TOKEN, token_type: "bearer" });
  configure();
  installFetch();
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function setCookies(response: Response): string[] {
  return response.headers.getSetCookie();
}

function cookieHeader(response: Response, name: string): string | undefined {
  return setCookies(response).find((header) => header.startsWith(`${name}=`));
}

function cookieValue(response: Response, name: string): string {
  const header = cookieHeader(response, name);
  if (!header) throw new Error(`no ${name} cookie`);
  return decodeURIComponent(header.slice(name.length + 1).split(";")[0]);
}

function decodeFlow(sealed: string): OidcFlow {
  return JSON.parse(Buffer.from(sealed.split(".")[0], "base64url").toString("utf8")) as OidcFlow;
}

function isCleared(response: Response, name: string): boolean {
  const header = cookieHeader(response, name) ?? "";
  return /Max-Age=0/i.test(header) || /Expires=Thu, 01 Jan 1970/i.test(header);
}

async function begin(from?: string): Promise<{ response: Response; sealed: string; flow: OidcFlow; authorize: URL }> {
  const query = from === undefined ? "" : `?from=${encodeURIComponent(from)}`;
  const response = await start(new NextRequest(`${ORIGIN}/api/auth/oidc/start${query}`));
  const sealed = cookieValue(response, OIDC_FLOW_COOKIE);
  return { response, sealed, flow: decodeFlow(sealed), authorize: new URL(response.headers.get("location")!) };
}

function returning(sealed: string | null, query: Record<string, string>): NextRequest {
  const url = new URL(`${ORIGIN}/api/auth/oidc/callback`);
  for (const [name, value] of Object.entries(query)) url.searchParams.set(name, value);
  return new NextRequest(url, {
    headers: sealed === null ? {} : { cookie: `${OIDC_FLOW_COOKIE}=${sealed}` },
  });
}

function expectRefused(response: Response): void {
  expect(response.status).toBe(303);
  expect(response.headers.get("location")).toBe(FAILED);
  expect(isCleared(response, OIDC_FLOW_COOKIE)).toBe(true);
  expect(cookieHeader(response, SESSION_COOKIE_NAME)).toBeUndefined();
}

describe("GET /api/auth/oidc/start", () => {
  it("sends the browser to the provider with state, nonce and an S256 PKCE challenge", async () => {
    const { response, flow, authorize } = await begin();

    expect(response.status).toBe(303);
    expect(`${authorize.origin}${authorize.pathname}`).toBe(AUTHORIZE);
    const params = authorize.searchParams;
    expect(params.get("response_type")).toBe("code");
    expect(params.get("client_id")).toBe("mediflow-bff");
    expect(params.get("redirect_uri")).toBe(`${ORIGIN}/api/auth/oidc/callback`);
    expect(params.get("scope")).toBe("openid email");
    expect(params.get("state")).toBe(flow.state);
    expect(params.get("nonce")).toBe(flow.nonce);
    expect(params.get("code_challenge_method")).toBe("S256");
    // The challenge is base64url(SHA-256(verifier)); the verifier never leaves the server.
    expect(params.get("code_challenge")).toBe(createHash("sha256").update(flow.verifier).digest("base64url"));
    expect(authorize.toString()).not.toContain(flow.verifier);
    expect(flow.verifier).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(new Set([flow.state, flow.nonce, flow.verifier]).size).toBe(3);
  });

  it("keeps the flow in a short-lived, signed, httpOnly SameSite=Lax cookie", async () => {
    const development = cookieHeader((await begin()).response, OIDC_FLOW_COOKIE)!;
    expect(development).toMatch(/; HttpOnly/i);
    expect(development).toMatch(/; SameSite=lax/i);
    expect(development).toMatch(/; Path=\/api\/auth\/oidc/);
    expect(development).toMatch(/; Max-Age=600/);
    expect(development).not.toMatch(/; Secure/i);
    expect(development.split("=")[1].split(";")[0]).toMatch(/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{43}$/);

    vi.stubEnv("NODE_ENV", "production");
    expect(cookieHeader((await begin()).response, OIDC_FLOW_COOKIE)).toMatch(/; Secure/i);
  });

  it.each([
    ["/dashboard/patients?tab=open", "/dashboard/patients?tab=open"],
    ["//evil.example/steal", DEFAULT_RETURN_PATH],
    ["https://evil.example/steal", DEFAULT_RETURN_PATH],
    ["/\\evil.example", DEFAULT_RETURN_PATH],
  ])("keeps only a same-origin `from` path (%s)", async (from, expected) => {
    expect((await begin(from)).flow.returnTo).toBe(expected);
  });

  it("stays on the site when single sign-on is not configured", async () => {
    vi.stubEnv("OIDC_STATE_SECRET", "too-short");
    const response = await start(new NextRequest(`${ORIGIN}/api/auth/oidc/start`));

    expect(response.headers.get("location")).toBe(FAILED);
    expect(calls).toEqual([]);
  });

  it("refuses a discovery document that names another issuer", async () => {
    discovery.issuer = "https://evil.example/pool";
    const response = await start(new NextRequest(`${ORIGIN}/api/auth/oidc/start`));

    expect(response.headers.get("location")).toBe(FAILED);
    expect(isCleared(response, OIDC_FLOW_COOKIE)).toBe(true);
  });

  it("refuses a provider without S256 PKCE or with plain-http endpoints", async () => {
    discovery.code_challenge_methods_supported = ["plain"];
    expect((await start(new NextRequest(`${ORIGIN}/api/auth/oidc/start`))).headers.get("location")).toBe(FAILED);

    discovery.code_challenge_methods_supported = ["S256"];
    discovery.authorization_endpoint = "http://login.idp.test.example/oauth2/authorize";
    expect((await start(new NextRequest(`${ORIGIN}/api/auth/oidc/start`))).headers.get("location")).toBe(FAILED);
  });

  it("fetches discovery server-side once and caches it", async () => {
    await begin();
    await begin();

    expect(calls.filter((call) => call.url === DISCOVERY_URL)).toHaveLength(1);
    expect(calls[0].init.redirect).toBe("error");
  });
});

describe("GET /api/auth/oidc/callback", () => {
  it("redeems the code with PKCE, passes the nonce to the API and opens the session", async () => {
    const { sealed, flow } = await begin("/dashboard/encounters");
    calls.length = 0;

    const response = await callback(returning(sealed, { code: "synthetic-code", state: flow.state }));

    expect(response.status).toBe(303);
    expect(response.headers.get("location")).toBe("/dashboard/encounters");
    const [tokenCall, exchangeCall] = calls.filter((call) => call.url !== DISCOVERY_URL);
    expect(tokenCall.url).toBe(TOKEN);
    expect(tokenCall.init.method).toBe("POST");
    const form = new URLSearchParams(String(tokenCall.init.body));
    expect(Object.fromEntries(form)).toEqual({
      grant_type: "authorization_code",
      code: "synthetic-code",
      redirect_uri: `${ORIGIN}/api/auth/oidc/callback`,
      client_id: "mediflow-bff",
      code_verifier: flow.verifier,
    });
    const headers = tokenCall.init.headers as Record<string, string>;
    expect(headers.Authorization).toBe(
      `Basic ${Buffer.from("mediflow-bff:synthetic-client-secret").toString("base64")}`
    );
    // Nonce passthrough: the API checks the ID token against the nonce from this flow.
    expect(exchangeCall.url).toBe(EXCHANGE);
    expect(exchangeCall.init.method).toBe("POST");
    expect(JSON.parse(String(exchangeCall.init.body))).toEqual({ id_token: ID_TOKEN, nonce: flow.nonce });
    expect(cookieValue(response, SESSION_COOKIE_NAME)).toBe(SESSION_TOKEN);
    expect(isCleared(response, OIDC_FLOW_COOKIE)).toBe(true);
    expect(response.headers.get("location")).not.toContain(SESSION_TOKEN);
  });

  it("sets the session cookie exactly like password login", async () => {
    for (const environment of ["test", "production"]) {
      vi.stubEnv("NODE_ENV", environment);
      const { sealed, flow } = await begin();
      const sso = await callback(returning(sealed, { code: "synthetic-code", state: flow.state }));
      const password = await passwordLogin(new NextRequest(`${ORIGIN}/api/auth/login`, {
        method: "POST", body: JSON.stringify({ email: "synthetic@example.com", password: "synthetic" }),
      }));

      const ssoCookie = cookieHeader(sso, SESSION_COOKIE_NAME)!;
      expect(ssoCookie).toBe(cookieHeader(password, SESSION_COOKIE_NAME));
      expect(ssoCookie).toMatch(/; Path=\/; /);
      expect(ssoCookie).toMatch(/; Max-Age=1800/);
      expect(ssoCookie).toMatch(/; HttpOnly/i);
      expect(ssoCookie).toMatch(/; SameSite=lax/i);
      expect(/; Secure/i.test(ssoCookie)).toBe(environment === "production");
    }
  });

  it("refuses a state that does not match the flow cookie", async () => {
    const { sealed } = await begin();
    calls.length = 0;

    const response = await callback(returning(sealed, { code: "synthetic-code", state: "another-attempts-state" }));

    expectRefused(response);
    expect(calls).toEqual([]);
  });

  it("refuses a callback without its flow cookie (login CSRF)", async () => {
    const { flow } = await begin();
    calls.length = 0;

    expectRefused(await callback(returning(null, { code: "synthetic-code", state: flow.state })));
    expect(calls).toEqual([]);
  });

  it("refuses a forged or foreign flow cookie", async () => {
    const { sealed, flow } = await begin();
    const [payload, mac] = sealed.split(".");
    const edited = { ...decodeFlow(sealed), returnTo: "/dashboard/billing" };
    const forged = `${Buffer.from(JSON.stringify(edited)).toString("base64url")}.${mac}`;
    const foreign = sealFlow(flow, "another-deployments-state-secret-0123456789");
    calls.length = 0;

    for (const cookie of [forged, foreign, `${payload}.`, payload, "garbage"]) {
      expectRefused(await callback(returning(cookie, { code: "synthetic-code", state: flow.state })));
    }
    expect(calls).toEqual([]);
  });

  it("refuses an expired attempt", async () => {
    const stale = newFlow("/dashboard", Date.now() - 11 * 60 * 1000);
    const sealed = sealFlow(stale, STATE_SECRET);

    expectRefused(await callback(returning(sealed, { code: "synthetic-code", state: stale.state })));
    expect(calls).toEqual([]);
  });

  it("refuses an error returned by the provider", async () => {
    const { sealed, flow } = await begin();
    calls.length = 0;

    expectRefused(await callback(returning(sealed, { error: "access_denied", state: flow.state })));
    expect(calls).toEqual([]);
  });

  it("refuses when the token endpoint or the API refuses", async () => {
    tokenResponse = () => json({ error: "invalid_grant" }, 400);
    let { sealed, flow } = await begin();
    expectRefused(await callback(returning(sealed, { code: "synthetic-code", state: flow.state })));
    expect(calls.some((call) => call.url === EXCHANGE)).toBe(false);

    tokenResponse = () => json({ id_token: ID_TOKEN });
    backendResponse = () => json({
      error_code: "invalid_credentials", message: "Single sign-on could not be completed.", correlation_id: "synthetic",
    }, 401);
    ({ sealed, flow } = await begin());
    expectRefused(await callback(returning(sealed, { code: "synthetic-code", state: flow.state })));
  });

  it("never redirects off-site, even for a validly signed return path", async () => {
    const flow = { ...newFlow("/dashboard"), returnTo: "https://evil.example/steal" };
    const sealed = sealFlow(flow, STATE_SECRET);

    const response = await callback(returning(sealed, { code: "synthetic-code", state: flow.state }));

    expect(response.headers.get("location")).toBe(DEFAULT_RETURN_PATH);
    expect(cookieValue(response, SESSION_COOKIE_NAME)).toBe(SESSION_TOKEN);
  });
});

describe("safeReturnPath (open-redirect guard)", () => {
  it.each([
    "/dashboard",
    "/dashboard/patients/7f1c?tab=history#notes",
    "/%2F%2Fevil.example",  // stays a path on this origin
  ])("accepts the same-origin path %s", (path) => {
    expect(safeReturnPath(path)).toBe(path);
  });

  it.each([
    undefined, null, 42, "", "dashboard", "//evil.example", "///evil.example", "/\\evil.example",
    "\\\\evil.example", "/\t/evil.example", "/\n/evil.example", "https://evil.example", "javascript:alert(1)",
    "/api/auth/logout", "/api", "/_next/static/chunk.js", `/${"a".repeat(600)}`,
  ])("refuses %j", (value) => {
    expect(safeReturnPath(value)).toBe(DEFAULT_RETURN_PATH);
  });
});

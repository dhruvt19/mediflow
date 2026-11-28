/**
 * AUD-017: security headers, Content-Security-Policy and cross-site request
 * protection for the BFF.
 */

import { describe, expect, it } from "vitest";
import { NextRequest } from "next/server";

import { proxy } from "@/proxy";
import { buildContentSecurityPolicy, createNonce } from "@/lib/security/csp";
import { addressedOrigin, checkMutationOrigin, parseAllowedOrigins } from "@/lib/security/origin";
import { STATIC_SECURITY_HEADERS } from "@/lib/security/static-headers.mjs";

const APP = "http://127.0.0.1:3000";

function request(path: string, init: { method?: string; headers?: Record<string, string> } = {}) {
  return new NextRequest(new URL(path, APP), {
    method: init.method ?? "GET",
    headers: { host: "127.0.0.1:3000", ...init.headers },
  });
}

describe("static security headers", () => {
  it("sets the baseline headers a scanner checks for", () => {
    const keys = STATIC_SECURITY_HEADERS.map((header) => header.key);
    expect(keys).toEqual(
      expect.arrayContaining([
        "X-Content-Type-Options",
        "X-Frame-Options",
        "Referrer-Policy",
        "Permissions-Policy",
      ])
    );
    expect(STATIC_SECURITY_HEADERS.find((h) => h.key === "X-Frame-Options")?.value).toBe("DENY");
  });
});

describe("Content-Security-Policy", () => {
  it("allows only nonce-bearing scripts and forbids framing and plugins", () => {
    const nonce = createNonce();
    const policy = buildContentSecurityPolicy(nonce);
    expect(policy).toContain(`script-src 'self' 'nonce-${nonce}' 'strict-dynamic'`);
    expect(policy).toContain("frame-ancestors 'none'");
    expect(policy).toContain("object-src 'none'");
    expect(policy).toContain("connect-src 'self'");
    expect(policy).not.toContain("unsafe-eval");
  });

  it("issues a different nonce every time", () => {
    expect(createNonce()).not.toBe(createNonce());
  });

  it("rejects a malformed nonce instead of emitting a broken policy", () => {
    expect(() => buildContentSecurityPolicy("x'; script-src *")).toThrow();
  });

  it("relaxes only what next dev needs in development", () => {
    const policy = buildContentSecurityPolicy(createNonce(), { development: true });
    expect(policy).toContain("'unsafe-eval'");
    expect(policy).not.toContain("upgrade-insecure-requests");
  });
});

describe("mutation origin check", () => {
  const base = { requestOrigin: APP };

  it("lets safe methods through without an origin", () => {
    expect(checkMutationOrigin({ ...base, method: "GET", headers: new Headers() }).allowed).toBe(true);
  });

  it("accepts a same-origin POST", () => {
    const headers = new Headers({ origin: APP, "sec-fetch-site": "same-origin" });
    expect(checkMutationOrigin({ ...base, method: "POST", headers })).toEqual({ allowed: true });
  });

  it.each([
    [{ origin: "https://evil.example" }, "origin_mismatch"],
    [{ origin: APP, "sec-fetch-site": "cross-site" }, "cross_site_fetch"],
    [{ origin: APP, "sec-fetch-site": "same-site" }, "cross_site_fetch"],
    [{}, "origin_missing"],
    [{ origin: "null" }, "origin_missing"],
    [{ referer: "https://evil.example/page" }, "origin_mismatch"],
  ])("refuses %j (%s)", (headers, reason) => {
    const verdict = checkMutationOrigin({ ...base, method: "DELETE", headers: new Headers(headers) });
    expect(verdict).toEqual({ allowed: false, reason });
  });

  it("falls back to the Referer's origin", () => {
    const headers = new Headers({ referer: `${APP}/dashboard/patients` });
    expect(checkMutationOrigin({ ...base, method: "PATCH", headers }).allowed).toBe(true);
  });

  it("accepts a configured public origin behind a TLS proxy", () => {
    const allowed = parseAllowedOrigins("https://mediflow.example.org, not a url");
    expect(allowed).toEqual(["https://mediflow.example.org"]);
    const headers = new Headers({ origin: "https://mediflow.example.org" });
    expect(checkMutationOrigin({ ...base, method: "POST", headers, allowedOrigins: allowed }).allowed).toBe(true);
  });

  it("derives the addressed origin from forwarding headers", () => {
    const headers = new Headers({
      host: "frontend:3000",
      "x-forwarded-host": "mediflow.example.org",
      "x-forwarded-proto": "https",
    });
    expect(addressedOrigin(headers, "http://frontend:3000")).toBe("https://mediflow.example.org");
  });
});

describe("proxy", () => {
  it("refuses a cross-site POST to the BFF with 403", async () => {
    const response = proxy(
      request("/api/patients", { method: "POST", headers: { origin: "https://evil.example" } })
    );
    expect(response.status).toBe(403);
    expect((await response.json()).error_code).toBe("cross_site_request_rejected");
  });

  it("passes a same-origin POST through to the route handler", () => {
    const response = proxy(request("/api/patients", { method: "POST", headers: { origin: APP } }));
    expect(response.status).toBe(200);
    expect(response.headers.get("x-middleware-next")).toBe("1");
  });

  it("puts a nonce policy on pages", () => {
    const response = proxy(request("/login"));
    const policy = response.headers.get("Content-Security-Policy") ?? "";
    expect(policy).toMatch(/script-src 'self' 'nonce-[A-Za-z0-9+/=]+' 'strict-dynamic'/);
    expect(response.headers.get("Strict-Transport-Security")).toBeNull();
  });

  it("adds HSTS only behind HTTPS", () => {
    const response = proxy(request("/login", { headers: { "x-forwarded-proto": "https" } }));
    expect(response.headers.get("Strict-Transport-Security")).toContain("max-age=");
  });

  it("still redirects a signed-out visitor away from the dashboard", () => {
    const response = proxy(request("/dashboard/patients"));
    expect(response.status).toBe(307);
    expect(response.headers.get("location")).toContain("/login?from=%2Fdashboard%2Fpatients");
  });
});

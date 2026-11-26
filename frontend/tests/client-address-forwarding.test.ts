// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const { backend, session } = vi.hoisted(() => ({ backend: vi.fn(), session: vi.fn() }));
vi.mock("server-only", () => ({}));
vi.mock("@/lib/backend", async (original) => ({ ...await original<typeof import("@/lib/backend")>(), backendFetch: backend }));
vi.mock("@/lib/session", () => ({ getSessionToken: session }));

import { forwardedForHeaders } from "@/lib/backend";
import { proxyMutation, proxyUpload } from "@/lib/api-proxy";
import { POST as login } from "@/app/api/auth/login/route";

afterEach(() => vi.resetAllMocks());

function headers(value?: string): Headers {
  return new Headers(value === undefined ? {} : { "x-forwarded-for": value });
}

function okResponse(): Response {
  return new Response(JSON.stringify({ access_token: "synthetic-token", token_type: "bearer" }), {
    status: 200, headers: { "Content-Type": "application/json" },
  });
}

function loginRequest(forwardedFor?: string): NextRequest {
  return new NextRequest("http://localhost/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email: "synthetic@example.com", password: "synthetic" }),
    headers: forwardedFor === undefined ? {} : { "x-forwarded-for": forwardedFor },
  });
}

describe("client address forwarding (AUD-009)", () => {
  it.each([
    ["127.0.0.1", "127.0.0.1"],
    ["198.51.100.7", "198.51.100.7"],
    ["::1", "::1"],
    ["::ffff:127.0.0.1", "::ffff:127.0.0.1"],
    ["2001:db8::1", "2001:db8::1"],
    // Upstream hops are kept in order, never replaced; the backend decides how far to trust them.
    ["192.0.2.1,198.51.100.7", "192.0.2.1, 198.51.100.7"],
    [" 192.0.2.1 ,  198.51.100.7 ", "192.0.2.1, 198.51.100.7"],
  ])("forwards the chain Next.js received: %s", (incoming, forwarded) => {
    expect(forwardedForHeaders(headers(incoming))).toEqual({ "X-Forwarded-For": forwarded });
  });

  it.each([
    ["absent", undefined],
    ["empty", ""],
    ["not an address", "unknown"],
    ["header injection attempt", "198.51.100.7\r\nX-Admin: 1"],
    ["empty hop", "198.51.100.7,"],
    ["bracketed", "[::1]"],
    ["too many hops", Array(21).fill("198.51.100.7").join(",")],
    ["oversized", "1".repeat(2049)],
  ])("drops a %s chain so the backend falls back to the BFF address", (_label, incoming) => {
    let value: Headers;
    try {
      value = headers(incoming);
    } catch {
      return; // The Headers API itself rejects the value; nothing can be forwarded.
    }
    expect(forwardedForHeaders(value)).toEqual({});
  });

  it("forwards the browser address on login", async () => {
    backend.mockResolvedValue(okResponse());
    const response = await login(loginRequest("198.51.100.7"));
    expect(response.status).toBe(200);
    const [path, init] = backend.mock.calls[0];
    expect(path).toBe("/api/v1/auth/login");
    expect(init.headers).toEqual({
      "Content-Type": "application/x-www-form-urlencoded",
      "X-Forwarded-For": "198.51.100.7",
    });
    expect(init.body).toBe("username=synthetic%40example.com&password=synthetic");
  });

  it("sends no forwarding header on login when Next.js supplied none", async () => {
    backend.mockResolvedValue(okResponse());
    await login(loginRequest());
    expect(backend.mock.calls[0][1].headers).toEqual({ "Content-Type": "application/x-www-form-urlencoded" });
  });

  it("forwards the browser address on proxied mutations and uploads", async () => {
    session.mockResolvedValue("synthetic-token");
    backend.mockImplementation(async () => new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }));
    await proxyMutation(new NextRequest("http://localhost/api/probe", {
      method: "POST", body: "{}", headers: { "x-forwarded-for": "198.51.100.8" },
    }), "/api/v1/probe", "POST");
    const form = new FormData();
    form.set("field", "synthetic");
    await proxyUpload(new NextRequest("http://localhost/api/probe", {
      method: "POST", body: form, headers: { "x-forwarded-for": "198.51.100.9" },
    }), "/api/v1/probe");
    expect(backend.mock.calls[0][1].headers["X-Forwarded-For"]).toBe("198.51.100.8");
    expect(backend.mock.calls[0][1].headers.Authorization).toBe("Bearer synthetic-token");
    expect(backend.mock.calls[1][1].headers["X-Forwarded-For"]).toBe("198.51.100.9");
  });
});

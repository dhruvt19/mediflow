// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const { backend, session } = vi.hoisted(() => ({ backend: vi.fn(), session: vi.fn() }));
vi.mock("server-only", () => ({}));
vi.mock("@/lib/backend", async (original) => ({ ...await original<typeof import("@/lib/backend")>(), backendFetch: backend }));
vi.mock("@/lib/session", () => ({ getSessionToken: session }));

import { proxyMutation, proxyQuery, proxyUpload, proxyBinaryGet } from "@/lib/api-proxy";
import { POST as login } from "@/app/api/auth/login/route";

afterEach(() => vi.resetAllMocks());

describe("quota guidance through Next.js", () => {
  it.each(["mutation", "query", "upload", "binary", "login"])("relays 429 Retry-After for %s", async (kind) => {
    session.mockResolvedValue("synthetic-token");
    const body = { error_code: "usage_limit_exceeded", message: "Retry later.", correlation_id: "synthetic", details: null };
    backend.mockResolvedValue(new Response(JSON.stringify(body), {
      status: 429, headers: { "Retry-After": "17", "Content-Type": "application/json" },
    }));
    let result: Response;
    if (kind === "mutation") {
      result = await proxyMutation(new NextRequest("http://localhost/api/probe", {
        method: "POST", body: "{}", headers: { "Idempotency-Key": "same-key" },
      }), "/api/v1/probe", "POST");
      expect(backend.mock.calls[0][1].headers["Idempotency-Key"]).toBe("same-key");
    } else if (kind === "query") result = await proxyQuery("/api/v1/probe");
    else if (kind === "binary") result = await proxyBinaryGet("/api/v1/probe");
    else if (kind === "upload") {
      const form = new FormData();
      form.set("field", "synthetic");
      result = await proxyUpload(new NextRequest("http://localhost/api/probe", { method: "POST", body: form }), "/api/v1/probe");
    } else result = await login(new NextRequest("http://localhost/api/auth/login", {
      method: "POST", body: JSON.stringify({ email: "synthetic@example.com", password: "synthetic" }),
    }));
    expect(result.status).toBe(429);
    expect(result.headers.get("Retry-After")).toBe("17");
    expect(await result.json()).toEqual(body);
  });
});

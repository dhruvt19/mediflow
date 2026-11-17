// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const { cookies } = vi.hoisted(() => ({ cookies: vi.fn() }));
vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ cookies }));

import { getCurrentUser } from "@/lib/session";
import { apiGet } from "@/lib/api";
import { proxyMutation, proxyQuery, proxyUpload, proxyBinaryGet } from "@/lib/api-proxy";
import { POST as login } from "@/app/api/auth/login/route";
import { IdempotentSubmitter } from "@/lib/idempotent-submission";

function signedIn() {
  const store = { get: vi.fn(() => ({ value: "synthetic-token" })), delete: vi.fn(), set: vi.fn() };
  cookies.mockResolvedValue(store);
  return store;
}
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.resetAllMocks(); });

describe("outage-safe consumers using the actual transport", () => {
  it("resolves a readable authenticated user without changing the cookie", async () => {
    const store = signedIn();
    const user = { id: "synthetic", email: "synthetic@example.com", full_name: "Synthetic",
      role: "doctor", is_active: true, created_at: "2026-11-03T00:00:00Z" };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(user))));
    expect(await getCurrentUser()).toEqual(user);
    expect(store.delete).not.toHaveBeenCalled();
  });

  it("does not contact the backend when no session cookie exists", async () => {
    cookies.mockResolvedValue({ get: () => undefined });
    const send = vi.fn(); vi.stubGlobal("fetch", send);
    expect(await getCurrentUser()).toBeNull();
    expect(await apiGet("/api/v1/patients")).toMatchObject({ status: 401 });
    expect(send).not.toHaveBeenCalled();
  });
  it.each([401, 403])("recognizes confirmed authentication refusal %i", async (status) => {
    const store = signedIn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status })));
    expect(await getCurrentUser()).toBeNull();
    expect(store.delete).not.toHaveBeenCalled();
  });

  it.each([429, 500, 503])("does not convert upstream %i into signed-out state", async (status) => {
    const store = signedIn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status })));
    await expect(getCurrentUser()).rejects.toMatchObject({ kind: "unavailable" });
    expect(store.delete).not.toHaveBeenCalled();
  });

  it("returns a typed read failure and preserves the session on connection refusal", async () => {
    const store = signedIn();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("PRIVATE")));
    await expect(getCurrentUser()).rejects.toMatchObject({ kind: "unavailable" });
    expect(await apiGet("/api/v1/patients")).toMatchObject({ ok: false, status: 503, data: null });
    expect(store.delete).not.toHaveBeenCalled();
  });

  it("does not accept malformed 200 responses as a user or successful data", async () => {
    signedIn();
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response("invalid"))));
    await expect(getCurrentUser()).rejects.toMatchObject({ kind: "invalid_response" });
    expect(await apiGet("/api/v1/patients")).toMatchObject({ ok: false, status: 502, data: null });
  });

  it("does not relay an unexpected upstream debug/error object", async () => {
    signedIn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      error_code: "unexpected", message: "failure", correlation_id: "synthetic", stack: "SECRET-INTERNAL",
    }), { status: 500 })));
    const response = await proxyQuery("/api/v1/probe");
    expect(response.status).toBe(502);
    const body = await response.json();
    expect(body.error_code).toBe("backend_invalid_response");
    expect(JSON.stringify(body)).not.toContain("SECRET-INTERNAL");
  });

  it.each(["mutation", "query", "upload", "binary", "login"])("maps connection refusal through %s", async (kind) => {
    const store = signedIn();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("SECRET-URL")));
    let response: Response;
    if (kind === "mutation") response = await proxyMutation(new NextRequest("http://localhost/api/probe", { method: "POST", body: "{}" }), "/api/v1/probe", "POST");
    else if (kind === "query") response = await proxyQuery("/api/v1/probe");
    else if (kind === "binary") response = await proxyBinaryGet("/api/v1/probe");
    else if (kind === "upload") {
      const form = new FormData(); form.set("text", "synthetic");
      response = await proxyUpload(new NextRequest("http://localhost/api/probe", { method: "POST", body: form }), "/api/v1/probe");
    } else response = await login(new NextRequest("http://localhost/api/auth/login", {
      method: "POST", body: JSON.stringify({ email: "synthetic@example.com", password: "synthetic" }),
    }));
    expect(response.status).toBe(503);
    const body = await response.json();
    expect(body.error_code).toBe("backend_unavailable");
    expect(JSON.stringify(body)).not.toContain("SECRET");
    expect(store.delete).not.toHaveBeenCalled();
    expect(response.headers.has("set-cookie")).toBe(false);
    if (["mutation", "upload"].includes(kind)) expect(body.message).toContain("may have been saved");
  });

  it("retains a same-key retry after the backend commits but its body is lost", async () => {
    signedIn();
    const keys: string[] = [];
    const saved = new Map<string, string>();
    let commits = 0;
    let lose = true;
    vi.stubGlobal("fetch", vi.fn(async (_url, init: RequestInit) => {
      const key = (init.headers as Record<string, string>)["Idempotency-Key"];
      keys.push(key);
      if (!saved.has(key)) saved.set(key, JSON.stringify({ id: ++commits }));
      if (lose) {
        lose = false;
        return new Response(new ReadableStream({ start(c) { c.error(new Error("lost")); } }), { status: 201 });
      }
      return new Response(saved.get(key), { status: 201 });
    }));
    const submitter = new IdempotentSubmitter();
    const send = (key: string) => proxyMutation(new NextRequest("http://localhost/api/probe", {
      method: "POST", body: "{}", headers: { "Idempotency-Key": key },
    }), "/api/v1/probe", "POST");
    const first = await submitter.submit({ fingerprint: "same" }, send, () => "not saved");
    expect(first).toMatchObject({ kind: "failure", uncertain: true, status: 502 });
    expect(first.kind === "failure" && first.message).toContain("may have been saved");
    expect(await submitter.submit({ fingerprint: "same" }, send, () => "not saved"))
      .toMatchObject({ kind: "success", data: { id: 1 } });
    expect(keys[0]).toBe(keys[1]);
    expect(commits).toBe(1);
  });

  it("retains cancelled proxy submissions even though HTTP 499 is a 4xx", async () => {
    const submitter = new IdempotentSubmitter();
    const keys: string[] = [];
    const send = async (key: string) => {
      keys.push(key);
      return new Response(JSON.stringify({ error_code: "backend_cancelled", message: "May have been saved." }), { status: 499 });
    };
    expect(await submitter.submit({ fingerprint: "same" }, send, () => "failed"))
      .toMatchObject({ uncertain: true });
    await submitter.submit({ fingerprint: "same" }, send, () => "failed");
    expect(keys[0]).toBe(keys[1]);
  });

  it("maps a body deadline to a safe uncertain 504 without another dispatch", async () => {
    signedIn(); vi.useFakeTimers(); vi.stubEnv("BACKEND_MUTATION_TIMEOUT_MS", "17");
    let started!: () => void;
    const began = new Promise<void>((resolve) => { started = resolve; });
    const fetchMock = vi.fn(async () => {
      started(); return new Response(new ReadableStream());
    });
    vi.stubGlobal("fetch", fetchMock);
    const pending = proxyMutation(new NextRequest("http://localhost/api/probe", {
      method: "POST", body: "{}",
    }), "/api/v1/probe", "POST");
    await began;
    await vi.advanceTimersByTimeAsync(17);
    const response = await pending;
    expect(response.status).toBe(504);
    expect(await response.json()).toMatchObject({ error_code: "backend_timeout", details: { outcome: "unknown" } });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("joins simultaneous same-payload submissions while the upstream body is pending", async () => {
    signedIn();
    let body!: ReadableStreamDefaultController<Uint8Array>;
    let started!: () => void;
    const began = new Promise<void>((resolve) => { started = resolve; });
    const fetchMock = vi.fn(async () => {
      started(); return new Response(new ReadableStream({ start(c) { body = c; } }));
    });
    vi.stubGlobal("fetch", fetchMock);
    const submitter = new IdempotentSubmitter();
    const send = (key: string) => proxyMutation(new NextRequest("http://localhost/api/probe", {
      method: "POST", body: "{}", headers: { "Idempotency-Key": key },
    }), "/api/v1/probe", "POST");
    const first = submitter.submit({ fingerprint: "same" }, send, () => "failed");
    await began;
    const second = submitter.submit({ fingerprint: "same" }, send, () => "failed");
    body.enqueue(new TextEncoder().encode('{"id":1}')); body.close();
    expect(await first).toMatchObject({ kind: "success", data: { id: 1 } });
    expect(await second).toEqual(await first);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("does not rewrite headers or append JSON after a binary stream fails", async () => {
    signedIn();
    let body!: ReadableStreamDefaultController<Uint8Array>;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(new ReadableStream({ start(c) { body = c; } }), {
      headers: { "Content-Type": "application/pdf", "Content-Disposition": 'attachment; filename="synthetic.pdf"' },
    })));
    const response = await proxyBinaryGet("/api/v1/patient-files/synthetic/content");
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toBe("application/pdf");
    const reader = response.body!.getReader();
    const first = reader.read(); body.enqueue(new Uint8Array([37, 80, 68, 70]));
    expect((await first).value).toEqual(new Uint8Array([37, 80, 68, 70]));
    const check = expect(reader.read()).rejects.toMatchObject({ kind: "interrupted" });
    body.error(new TypeError("PRIVATE")); await check;
    expect(response.status).toBe(200);
  });

  it("drops compressed Content-Length when forwarding a decoded file body", async () => {
    signedIn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("decoded-pdf", {
      headers: { "Content-Type": "application/pdf", "Content-Encoding": "gzip", "Content-Length": "5" },
    })));
    const response = await proxyBinaryGet("/api/v1/patient-files/synthetic/content");
    expect(response.headers.has("content-length")).toBe(false);
    expect(response.headers.has("content-encoding")).toBe(false);
    expect(await response.text()).toBe("decoded-pdf");
  });
});

// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { boundedFetch } from "@/lib/request-transport";
import { backendFetch, readBackendJson } from "@/lib/backend";
import { BackendTransportError } from "@/lib/transport-errors";

beforeEach(() => vi.useFakeTimers());
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

describe("whole transport deadline", () => {
  it("preserves status, headers and JSON, and cleans caller listeners", async () => {
    const caller = new AbortController();
    const remove = vi.spyOn(caller.signal, "removeEventListener");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"ok":true}', {
      status: 201, headers: { "Retry-After": "3" },
    })));
    const response = await boundedFetch("http://fake.invalid", { signal: caller.signal }, 100);
    expect(response.status).toBe(201);
    expect(response.headers.get("retry-after")).toBe("3");
    expect(await response.json()).toEqual({ ok: true });
    expect(remove).toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("maps a refused connection without retaining its sensitive cause", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("SECRET-UPSTREAM-URL")));
    const error = await boundedFetch("http://fake.invalid", undefined, 100).catch((e) => e);
    expect(error).toBeInstanceOf(BackendTransportError);
    expect(error.kind).toBe("unavailable");
    expect(String(error)).not.toContain("SECRET");
    expect(error.cause).toBeUndefined();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("bounds header waits even if fetch ignores AbortSignal", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => undefined)));
    const pending = boundedFetch("http://fake.invalid", undefined, 100);
    const check = expect(pending).rejects.toMatchObject({ kind: "timeout" });
    await vi.advanceTimersByTimeAsync(100);
    await check;
    expect(vi.getTimerCount()).toBe(0);
  });

  it("keeps the deadline after headers and aborts a stalled body", async () => {
    const cancel = vi.fn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(new ReadableStream({ cancel }))));
    const response = await boundedFetch("http://fake.invalid", undefined, 100);
    const check = expect(response.json()).rejects.toMatchObject({ kind: "timeout" });
    await vi.advanceTimersByTimeAsync(100);
    await check;
    expect(cancel).toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("errors a partial binary stream without adding JSON or buffering the rest", async () => {
    let upstream!: ReadableStreamDefaultController<Uint8Array>;
    const pull = vi.fn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(new ReadableStream({
      start(c) { upstream = c; }, pull,
    }, { highWaterMark: 0 }))));
    const response = await boundedFetch("http://fake.invalid", undefined, 100);
    expect(pull).not.toHaveBeenCalled();
    const reader = response.body!.getReader();
    const first = reader.read();
    upstream.enqueue(new Uint8Array([1, 2, 3]));
    expect((await first).value).toEqual(new Uint8Array([1, 2, 3]));
    const check = expect(reader.read()).rejects.toMatchObject({ kind: "interrupted" });
    upstream.error(new Error("SENSITIVE-BODY"));
    await check;
    expect(vi.getTimerCount()).toBe(0);
  });

  it.each(["before", "headers", "body"])("composes caller cancellation: %s", async (stage) => {
    const caller = new AbortController();
    const send = vi.fn(() => stage === "body"
      ? Promise.resolve(new Response(new ReadableStream())) : new Promise<Response>(() => undefined));
    vi.stubGlobal("fetch", send);
    if (stage === "before") caller.abort("PRIVATE-REASON");
    const pending = boundedFetch("http://fake.invalid", { signal: caller.signal }, 100);
    if (stage === "body") {
      const response = await pending;
      const check = expect(response.text()).rejects.toMatchObject({ kind: "cancelled" });
      caller.abort("PRIVATE-REASON");
      await check;
    } else {
      const check = expect(pending).rejects.toMatchObject({ kind: "cancelled" });
      caller.abort("PRIVATE-REASON");
      await check;
    }
    if (stage === "before") expect(send).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("cleans up when a downstream consumer cancels a download", async () => {
    const cancel = vi.fn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(new ReadableStream({ cancel }))));
    const response = await boundedFetch("http://fake.invalid", undefined, 100);
    await response.body!.cancel();
    expect(cancel).toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("disposes a late response after the header deadline", async () => {
    let finish!: (response: Response) => void;
    const cancel = vi.fn();
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { finish = resolve; })));
    const pending = boundedFetch("http://fake.invalid", undefined, 100);
    const check = expect(pending).rejects.toMatchObject({ kind: "timeout" });
    await vi.advanceTimersByTimeAsync(100);
    await check;
    finish(new Response(new ReadableStream({ cancel })));
    await Promise.resolve();
    expect(cancel).toHaveBeenCalled();
  });

  it("rejects malformed JSON instead of returning successful null data", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"partial":')));
    await expect(readBackendJson(await boundedFetch("http://fake.invalid", undefined, 100)))
      .rejects.toMatchObject({ kind: "invalid_response" });
    expect(vi.getTimerCount()).toBe(0);
  });

  it("uses reviewed request-class defaults and configurable bounds", async () => {
    vi.stubEnv("BACKEND_READ_TIMEOUT_MS", "17");
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => undefined)));
    const pending = backendFetch("/api/v1/probe");
    const check = expect(pending).rejects.toMatchObject({ kind: "timeout" });
    await vi.advanceTimersByTimeAsync(17);
    await check;
    vi.stubEnv("BACKEND_READ_TIMEOUT_MS", "0");
    expect(() => backendFetch("/api/v1/probe")).toThrow(BackendTransportError);
  });
});

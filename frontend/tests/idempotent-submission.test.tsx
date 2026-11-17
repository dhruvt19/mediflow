/**
 * MF-04: one Idempotency-Key per logical submission.
 *
 * The network is replaced by a simulated backend that follows
 * `IdempotencyService`: reserve the key, run the side effect once, store the
 * success, replay it for the same payload, reject a changed payload with
 * `idempotency_key_reused`, and answer `idempotency_key_replay_in_progress`
 * while the first request is still running. Upload fingerprints include the
 * file bytes, as the real upload endpoint does. This is mocked verification:
 * no Next.js proxy, FastAPI process, or database is involved.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";

import {
  AMBIGUOUS_RESPONSE_MESSAGE,
  AMBIGUOUS_TRANSPORT_MESSAGE,
  IdempotentSubmitter,
  jsonSubmissionFingerprint,
  UNREADABLE_PAYLOAD_MESSAGE,
  UNRESOLVED_LIMIT_MESSAGE,
  UPLOAD_HASHING_UNAVAILABLE_MESSAGE,
} from "@/lib/idempotent-submission";
import { useJsonMutation } from "@/lib/use-json-mutation";
import { useUploadMutation } from "@/lib/use-upload-mutation";

const webCrypto = globalThis.crypto;

/**
 * deliver: commit and respond. lose-after-commit: commit, then drop the
 * response. disconnect-while-running: reserve the key, drop the connection at
 * once, and commit only when `releaseHeld()` is called.
 */
type Outcome = "deliver" | "lose-after-commit" | "disconnect-while-running";

interface Effect {
  id: string;
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function errorResponse(status: number, errorCode: string): Response {
  return jsonResponse(status, {
    error_code: errorCode,
    message: `Synthetic ${errorCode}`,
    correlation_id: "synthetic",
  });
}

async function serverFingerprint(path: string, body: BodyInit | null | undefined) {
  if (body instanceof FormData) {
    const fields: unknown[] = [];
    for (const [name, value] of body.entries()) {
      fields.push(typeof value === "string" ? [name, value] : [name, await value.text()]);
    }
    return `${path} ${JSON.stringify(fields)}`;
  }
  const parsed = JSON.parse(String(body));
  return `${path} ${JSON.stringify(parsed, Object.keys(parsed).sort())}`;
}

function idempotencyKeyOf(init: RequestInit | undefined): string {
  return (init?.headers as Record<string, string>)["Idempotency-Key"];
}

/** Simulated backend with the same commit/replay rules as IdempotencyService. */
function simulatedBackend() {
  const store = new Map<string, { fingerprint: string; body: Effect } | "reserved">();
  const outcomes: Outcome[] = [];
  const gates: Array<() => void> = [];
  let holdNext = false;
  const state = { effects: 0, keys: [] as string[], bodies: [] as BodyInit[] };

  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
    const key = idempotencyKeyOf(init);
    state.keys.push(key);
    state.bodies.push(init?.body as BodyInit);
    const fingerprint = await serverFingerprint(path, init?.body);
    const outcome = outcomes.shift() ?? "deliver";
    const existing = store.get(key);
    if (existing === "reserved") return errorResponse(409, "idempotency_key_replay_in_progress");
    if (existing) {
      if (existing.fingerprint !== fingerprint) return errorResponse(409, "idempotency_key_reused");
      if (outcome === "lose-after-commit") throw new TypeError("Failed to fetch");
      return jsonResponse(201, existing.body);
    }
    store.set(key, "reserved");
    if (outcome === "disconnect-while-running") {
      gates.push(() => {
        state.effects += 1;
        store.set(key, { fingerprint, body: { id: `effect-${state.effects}` } });
      });
      throw new TypeError("Failed to fetch");
    }
    if (holdNext) {
      holdNext = false;
      await new Promise<void>((release) => gates.push(release));
    }
    state.effects += 1;
    const body = { id: `effect-${state.effects}` };
    store.set(key, { fingerprint, body });
    if (outcome === "lose-after-commit") throw new TypeError("Failed to fetch");
    return jsonResponse(201, body);
  });

  vi.stubGlobal("fetch", fetchMock);
  return {
    state,
    fetchMock,
    next(...queued: Outcome[]) {
      outcomes.push(...queued);
    },
    holdNextCommit() {
      holdNext = true;
    },
    releaseHeld() {
      gates.splice(0).forEach((release) => release());
    },
  };
}

const PATH = "/api/invoices/inv-1/payments";
const PAYMENT = { amount_minor: 1500, method: "card", reference: "synthetic-ref" };

async function submitJson(
  hook: { current: ReturnType<typeof useJsonMutation<Effect>> },
  body: unknown,
  path = PATH
) {
  let result: Effect | null = null;
  await act(async () => {
    result = await hook.current.mutate(path, "POST", body);
  });
  return result as Effect | null;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
});

describe("JSON mutations", () => {
  it("retries a committed request with a lost response under the same key, with one effect", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useJsonMutation<Effect>());

    server.next("lose-after-commit");
    expect(await submitJson(result, PAYMENT)).toBeNull();
    expect(result.current.error).toBe(AMBIGUOUS_TRANSPORT_MESSAGE);
    expect(server.state.effects).toBe(1);

    const retried = await submitJson(result, { ...PAYMENT });
    expect(retried).toEqual({ id: "effect-1" });
    expect(result.current.error).toBeNull();
    expect(server.state.keys).toHaveLength(2);
    expect(server.state.keys[1]).toBe(server.state.keys[0]);
    expect(server.state.effects).toBe(1);
  });

  it("treats a reordered but equivalent payload as the same submission", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useJsonMutation<Effect>());

    server.next("lose-after-commit");
    await submitJson(result, PAYMENT);
    await submitJson(result, { reference: "synthetic-ref", method: "card", amount_minor: 1500 });
    expect(server.state.keys[1]).toBe(server.state.keys[0]);
    expect(server.state.effects).toBe(1);
  });

  it("gives a changed payload a different key, even after an ambiguous failure", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useJsonMutation<Effect>());

    server.next("lose-after-commit");
    await submitJson(result, PAYMENT);
    await submitJson(result, { ...PAYMENT, amount_minor: 1600 });
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);

    await submitJson(result, PAYMENT, "/api/invoices/inv-2/payments");
    expect(new Set(server.state.keys).size).toBe(3);
    // The server never saw one key with two payloads.
    expect(server.fetchMock).toHaveBeenCalledTimes(3);
  });

  it("keeps an uncertain submission recoverable after a different submission (A lost, B, retry A)", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useJsonMutation<Effect>());
    const paymentB = { ...PAYMENT, amount_minor: 2500 };

    server.next("lose-after-commit");
    expect(await submitJson(result, PAYMENT)).toBeNull();
    expect(await submitJson(result, paymentB)).toEqual({ id: "effect-2" });
    expect(await submitJson(result, PAYMENT)).toEqual({ id: "effect-1" });

    const [keyA, keyB, retryA] = server.state.keys;
    expect(keyB).not.toBe(keyA);
    expect(retryA).toBe(keyA);
    expect(server.state.effects).toBe(2);
  });

  it("keeps several uncertain submissions recoverable at once", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useJsonMutation<Effect>());
    const bodies = [1, 2, 3].map((n) => ({ ...PAYMENT, amount_minor: n }));

    server.next("lose-after-commit", "lose-after-commit", "lose-after-commit");
    for (const body of bodies) await submitJson(result, body);
    for (const body of [...bodies].reverse()) await submitJson(result, body);

    expect(server.state.keys.slice(3)).toEqual(server.state.keys.slice(0, 3).reverse());
    expect(server.state.effects).toBe(3);
  });

  it("gives a new submission after success a different key", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useJsonMutation<Effect>());

    expect(await submitJson(result, PAYMENT)).toEqual({ id: "effect-1" });
    expect(await submitJson(result, PAYMENT)).toEqual({ id: "effect-2" });
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    expect(server.state.effects).toBe(2);
  });

  it("shares one request between concurrent identical submissions and refuses a different one", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useJsonMutation<Effect>());

    server.holdNextCommit();
    let outcomes: Array<Effect | null> = [];
    await act(async () => {
      const first = result.current.mutate(PATH, "POST", PAYMENT);
      const second = result.current.mutate(PATH, "POST", { ...PAYMENT });
      const different = result.current.mutate(PATH, "POST", { ...PAYMENT, amount_minor: 1 });
      await vi.waitFor(() => expect(server.fetchMock).toHaveBeenCalledTimes(1));
      server.releaseHeld();
      outcomes = await Promise.all([first, second, different]);
    });

    expect(outcomes).toEqual([{ id: "effect-1" }, { id: "effect-1" }, null]);
    expect(server.fetchMock).toHaveBeenCalledTimes(1);
    expect(server.state.effects).toBe(1);
    expect(result.current.loading).toBe(false);
    expect(result.current.error).toBeNull();
  });

  it("keeps the key while the server is still processing a disconnected attempt", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useJsonMutation<Effect>());

    server.next("disconnect-while-running");
    expect(await submitJson(result, PAYMENT)).toBeNull();
    expect(result.current.error).toBe(AMBIGUOUS_TRANSPORT_MESSAGE);

    // The retry reaches the server before the first attempt commits.
    expect(await submitJson(result, PAYMENT)).toBeNull();
    expect(result.current.error).toBe("Synthetic idempotency_key_replay_in_progress");

    server.releaseHeld();
    expect(await submitJson(result, PAYMENT)).toEqual({ id: "effect-1" });
    expect(new Set(server.state.keys).size).toBe(1);
    expect(server.state.keys).toHaveLength(3);
    expect(server.state.effects).toBe(1);
  });

  it("starts a new key for a new hook instance (unmount, navigation, reload)", async () => {
    const server = simulatedBackend();
    const first = renderHook(() => useJsonMutation<Effect>());
    server.next("lose-after-commit");
    await submitJson(first.result, PAYMENT);
    first.unmount();

    const second = renderHook(() => useJsonMutation<Effect>());
    await submitJson(second.result, PAYMENT);
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    // Documented limitation: recovery does not survive a remount or reload.
    expect(server.state.effects).toBe(2);
  });

  it("writes no key or payload to browser storage", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useJsonMutation<Effect>());
    server.next("lose-after-commit");
    await submitJson(result, PAYMENT);
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    expect(document.cookie).toBe("");
  });
});

describe("retry policy", () => {
  type FirstAttempt = () => Promise<Response>;
  const respond =
    (status: number, code: string): FirstAttempt =>
    async () =>
      errorResponse(status, code);
  const reject =
    (error: Error): FirstAttempt =>
    async () => {
      throw error;
    };

  const retained: Array<[string, FirstAttempt, string]> = [
    ["transport failure", reject(new TypeError("Failed to fetch")), AMBIGUOUS_TRANSPORT_MESSAGE],
    ["timeout", reject(new DOMException("timed out", "TimeoutError")), AMBIGUOUS_TRANSPORT_MESSAGE],
    ["abort", reject(new DOMException("aborted", "AbortError")), AMBIGUOUS_TRANSPORT_MESSAGE],
    [
      "2xx with unreadable body",
      async () => new Response("<html>", { status: 201 }),
      AMBIGUOUS_RESPONSE_MESSAGE,
    ],
    [
      "409 replay in progress",
      respond(409, "idempotency_key_replay_in_progress"),
      "Synthetic idempotency_key_replay_in_progress",
    ],
    ["408 request timeout", respond(408, "request_timeout"), "Synthetic request_timeout"],
    ["429 rate limited", respond(429, "rate_limited"), "Synthetic rate_limited"],
    ["500 server error", respond(500, "internal_error"), "Synthetic internal_error"],
    ["502 provider failure", respond(502, "llm_provider_failed"), "Synthetic llm_provider_failed"],
    ["503 retryable", respond(503, "transaction_retryable"), "Synthetic transaction_retryable"],
    ["504 timeout", respond(504, "llm_timeout"), "Synthetic llm_timeout"],
  ];
  const cleared: Array<[string, FirstAttempt]> = [
    ["400 invalid data", respond(400, "payment_amount_invalid")],
    ["422 validation", respond(422, "validation_error")],
    ["401 session ended", respond(401, "not_authenticated")],
    ["403 forbidden", respond(403, "permission_denied")],
    ["404 not found", respond(404, "invoice_not_found")],
    ["409 domain conflict", respond(409, "invoice_not_payable")],
    ["409 key reused", respond(409, "idempotency_key_reused")],
    ["413 too large", respond(413, "patient_file_too_large")],
  ];

  async function twoAttempts(first: FirstAttempt) {
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(first)
      .mockImplementationOnce(async () => jsonResponse(201, { id: "ok" }));
    vi.stubGlobal("fetch", fetchMock);
    const { result } = renderHook(() => useJsonMutation<Effect>());

    expect(await submitJson(result, PAYMENT)).toBeNull();
    // No automatic retry: one call, one request.
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const firstError = result.current.error;
    expect(await submitJson(result, PAYMENT)).toEqual({ id: "ok" });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [firstKey, secondKey] = fetchMock.mock.calls.map(([, init]) => idempotencyKeyOf(init));
    return { firstError, firstKey, secondKey };
  }

  it.each(retained)("retains the key after %s", async (_label, first, message) => {
    const { firstError, firstKey, secondKey } = await twoAttempts(first);
    expect(firstError).toBe(message);
    expect(secondKey).toBe(firstKey);
  });

  it.each(cleared)("issues a new key after %s", async (_label, first) => {
    const { firstError, firstKey, secondKey } = await twoAttempts(first);
    expect(firstError).toMatch(/^Synthetic /);
    expect(secondKey).not.toBe(firstKey);
  });

  it("reports uncertainty when an error body is unreadable", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>", { status: 500 })));
    const { result } = renderHook(() => useJsonMutation<Effect>());
    await submitJson(result, PAYMENT);
    expect(result.current.error).toBe(AMBIGUOUS_RESPONSE_MESSAGE);
  });
});

describe("uploads", () => {
  const UPLOAD_PATH = "/api/patients/patient-1/files";

  function form(file: File, category = "lab_result"): FormData {
    const data = new FormData();
    data.append("file", file);
    data.append("category", category);
    data.append("original_filename", file.name);
    return data;
  }

  async function submitUpload(
    hook: { current: ReturnType<typeof useUploadMutation<Effect>> },
    data: FormData
  ) {
    let result: Effect | null = null;
    await act(async () => {
      result = await hook.current.upload(UPLOAD_PATH, data);
    });
    return result as Effect | null;
  }

  it("retries a lost upload response with the same key and equivalent contents, storing once", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useUploadMutation<Effect>());
    const file = new File(["synthetic lab bytes"], "lab.pdf", {
      type: "application/pdf",
      lastModified: 1,
    });

    server.next("lose-after-commit");
    expect(await submitUpload(result, form(file))).toBeNull();
    expect(result.current.error).toBe(AMBIGUOUS_TRANSPORT_MESSAGE);

    // The component rebuilds FormData from the same state on resubmit.
    expect(await submitUpload(result, form(file))).toEqual({ id: "effect-1" });
    expect(server.state.keys[1]).toBe(server.state.keys[0]);
    expect(server.state.effects).toBe(1);

    const [first, second] = server.state.bodies as FormData[];
    expect([...second.keys()]).toEqual([...first.keys()]);
    expect(second.get("category")).toBe(first.get("category"));
    const [firstFile, secondFile] = [first.get("file") as File, second.get("file") as File];
    expect(secondFile.name).toBe(firstFile.name);
    expect(await secondFile.text()).toBe(await firstFile.text());
  });

  it("gives a different file or field a different key", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useUploadMutation<Effect>());
    const file = new File(["a"], "lab.pdf", { type: "application/pdf", lastModified: 1 });

    server.next("lose-after-commit", "lose-after-commit");
    await submitUpload(result, form(file));
    await submitUpload(result, form(file, "imaging"));
    await submitUpload(
      result,
      form(new File(["ab"], "lab.pdf", { type: "application/pdf", lastModified: 1 }))
    );
    expect(new Set(server.state.keys).size).toBe(3);
  });

  it("never shares a key between different bytes with identical metadata (sequential)", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useUploadMutation<Effect>());
    const original = new File(["aaaa"], "lab.pdf", { type: "application/pdf", lastModified: 1 });
    const replaced = new File(["bbbb"], "lab.pdf", { type: "application/pdf", lastModified: 1 });

    server.next("lose-after-commit");
    await submitUpload(result, form(original));
    // Same name, size, type and lastModified; different bytes: a new submission.
    expect(await submitUpload(result, form(replaced))).toEqual({ id: "effect-2" });
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    expect(result.current.error).toBeNull();

    // The uncertain original is still recoverable under its own key.
    expect(await submitUpload(result, form(original))).toEqual({ id: "effect-1" });
    expect(server.state.keys[2]).toBe(server.state.keys[0]);
    expect(server.state.effects).toBe(2);
  });

  it("never shares an in-flight result between different bytes with identical metadata", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useUploadMutation<Effect>());
    const original = new File(["aaaa"], "lab.pdf", { type: "application/pdf", lastModified: 1 });
    const replaced = new File(["bbbb"], "lab.pdf", { type: "application/pdf", lastModified: 1 });

    server.holdNextCommit();
    let outcomes: Array<Effect | null> = [];
    await act(async () => {
      // Both calls start hashing in the same tick.
      const first = result.current.upload(UPLOAD_PATH, form(original));
      const second = result.current.upload(UPLOAD_PATH, form(replaced));
      await vi.waitFor(() => expect(server.fetchMock).toHaveBeenCalledTimes(1));
      server.releaseHeld();
      outcomes = await Promise.all([first, second]);
    });

    expect(outcomes).toEqual([{ id: "effect-1" }, null]);
    expect(server.fetchMock).toHaveBeenCalledTimes(1);
    expect(server.state.effects).toBe(1);
    const sent = (server.state.bodies[0] as FormData).get("file") as File;
    expect(await sent.text()).toBe("aaaa");
  });

  it("shares one request between concurrent uploads of identical bytes", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useUploadMutation<Effect>());
    const bytes = "synthetic identical bytes";

    server.holdNextCommit();
    let outcomes: Array<Effect | null> = [];
    await act(async () => {
      const first = result.current.upload(
        UPLOAD_PATH,
        form(new File([bytes], "lab.pdf", { type: "application/pdf", lastModified: 1 }))
      );
      const second = result.current.upload(
        UPLOAD_PATH,
        form(new File([bytes], "lab.pdf", { type: "application/pdf", lastModified: 2 }))
      );
      await vi.waitFor(() => expect(server.fetchMock).toHaveBeenCalledTimes(1));
      server.releaseHeld();
      outcomes = await Promise.all([first, second]);
    });

    expect(outcomes).toEqual([{ id: "effect-1" }, { id: "effect-1" }]);
    expect(server.fetchMock).toHaveBeenCalledTimes(1);
    expect(server.state.effects).toBe(1);
  });

  it("retries an unchanged upload after an uncertain 5xx with the same key, storing once", async () => {
    const server = simulatedBackend();
    const { result } = renderHook(() => useUploadMutation<Effect>());
    const file = new File(["bytes"], "lab.pdf", { type: "application/pdf", lastModified: 1 });

    server.next("disconnect-while-running");
    expect(await submitUpload(result, form(file))).toBeNull();
    expect(await submitUpload(result, form(file))).toBeNull();
    expect(result.current.error).toBe("Synthetic idempotency_key_replay_in_progress");
    server.releaseHeld();
    expect(await submitUpload(result, form(file))).toEqual({ id: "effect-1" });
    expect(new Set(server.state.keys).size).toBe(1);
    expect(server.state.effects).toBe(1);
  });

  it("refuses an unreadable file without sending a request or using a key", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const { result } = renderHook(() => useUploadMutation<Effect>());
    const unreadable = new File(["x"], "lab.pdf", { type: "application/pdf" });
    unreadable.arrayBuffer = () => Promise.reject(new DOMException("gone", "NotReadableError"));

    expect(await submitUpload(result, form(unreadable))).toBeNull();
    expect(result.current.error).toBe(UNREADABLE_PAYLOAD_MESSAGE);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    ["no crypto.subtle", { subtle: undefined }],
    ["subtle without digest", { subtle: {} }],
  ])(
    "fails closed without Web Crypto hashing (%s): zero requests, zero keys",
    async (_label, override) => {
      const server = simulatedBackend();
      const randomUUID = vi.fn(() => webCrypto.randomUUID());
      const getRandomValues = vi.fn((array: Uint8Array) => webCrypto.getRandomValues(array));
      vi.stubGlobal("crypto", { randomUUID, getRandomValues, ...override });
      const { result } = renderHook(() => useUploadMutation<Effect>());
      const file = new File(["bytes"], "lab.pdf", { type: "application/pdf", lastModified: 1 });

      for (let attempt = 0; attempt < 3; attempt += 1) {
        expect(await submitUpload(result, form(file))).toBeNull();
        expect(result.current.error).toBe(UPLOAD_HASHING_UNAVAILABLE_MESSAGE);
        expect(result.current.loading).toBe(false);
      }
      let concurrent: Array<Effect | null> = [];
      await act(async () => {
        concurrent = await Promise.all([
          result.current.upload(UPLOAD_PATH, form(file)),
          result.current.upload(UPLOAD_PATH, form(file)),
        ]);
      });

      expect(concurrent).toEqual([null, null]);
      expect(server.fetchMock).not.toHaveBeenCalled();
      expect(server.state.keys).toHaveLength(0);
      expect(server.state.effects).toBe(0);
      expect(randomUUID).not.toHaveBeenCalled();
      expect(getRandomValues).not.toHaveBeenCalled();
    }
  );

  it("follows the same retry policy as JSON mutations", async () => {
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(async () => errorResponse(503, "transaction_retryable"))
      .mockImplementationOnce(async () => errorResponse(422, "validation_error"))
      .mockImplementationOnce(async () => jsonResponse(201, { id: "ok" }));
    vi.stubGlobal("fetch", fetchMock);
    const { result } = renderHook(() => useUploadMutation<Effect>());
    const file = new File(["a"], "lab.pdf", { type: "application/pdf", lastModified: 1 });

    await submitUpload(result, form(file));
    await submitUpload(result, form(file));
    await submitUpload(result, form(file));
    const keys = fetchMock.mock.calls.map(([, init]) => idempotencyKeyOf(init));
    expect(keys[1]).toBe(keys[0]);
    expect(keys[2]).not.toBe(keys[1]);
  });
});

describe("unresolved submission limit", () => {
  const identity = (name: string) => ({ fingerprint: name });
  const fallback = (status: number) => `Synthetic fallback ${status}`;

  it("refuses a new submission at the limit and never evicts an uncertain one", async () => {
    const submitter = new IdempotentSubmitter(2);
    const keys: string[] = [];
    const lost = async (key: string): Promise<Response> => {
      keys.push(key);
      throw new TypeError("Failed to fetch");
    };
    const delivered = async (key: string): Promise<Response> => {
      keys.push(key);
      return jsonResponse(201, { id: key });
    };

    await submitter.submit(identity("A"), lost, fallback);
    await submitter.submit(identity("B"), lost, fallback);
    expect(submitter.unresolvedCount).toBe(2);

    const refused = await submitter.submit(identity("C"), delivered, fallback);
    expect(refused).toEqual({
      kind: "failure",
      message: UNRESOLVED_LIMIT_MESSAGE,
      status: null,
      uncertain: false,
    });
    expect(keys).toHaveLength(2);
    expect(submitter.unresolvedCount).toBe(2);

    // Both uncertain entries keep their keys.
    await submitter.submit(identity("B"), lost, fallback);
    expect(keys[2]).toBe(keys[1]);
    expect(await submitter.submit(identity("A"), delivered, fallback)).toEqual({
      kind: "success",
      data: { id: keys[0] },
    });
    expect(keys[3]).toBe(keys[0]);

    // Resolving A frees one slot for C.
    expect((await submitter.submit(identity("C"), delivered, fallback)).kind).toBe("success");
    expect(new Set(keys).size).toBe(3);
  });

  it("frees an entry on a final 4xx but not on an uncertain 5xx", async () => {
    const submitter = new IdempotentSubmitter(1);
    expect(
      await submitter.submit(identity("A"), async () => errorResponse(503, "x"), fallback)
    ).toMatchObject({ kind: "failure", status: 503, uncertain: true });
    expect(submitter.unresolvedCount).toBe(1);
    expect(
      await submitter.submit(identity("A"), async () => errorResponse(422, "y"), fallback)
    ).toMatchObject({ kind: "failure", status: 422, uncertain: false });
    expect(submitter.unresolvedCount).toBe(0);
  });

  it("retains keys for both transport failure and unreadable HTTP error bodies", async () => {
    const submitter = new IdempotentSubmitter();
    expect(
      await submitter.submit(
        identity("A"),
        async () => {
          throw new TypeError("Failed to fetch");
        },
        fallback
      )
    ).toEqual({
      kind: "failure",
      message: AMBIGUOUS_TRANSPORT_MESSAGE,
      status: null,
      uncertain: true,
    });
    expect(
      await submitter.submit(identity("B"), async () => new Response("<html>", { status: 404 }), fallback)
    ).toEqual({ kind: "failure", message: AMBIGUOUS_RESPONSE_MESSAGE, status: 404, uncertain: true });
    expect(submitter.unresolvedCount).toBe(2);
    await submitter.submit(identity("B"), async () => new Response(JSON.stringify({ message: "Not found" }), { status: 404 }), fallback);
    expect(submitter.unresolvedCount).toBe(1);
  });
});

describe("fingerprints", () => {
  it("scope a key to method and path as well as payload", () => {
    const body = { a: 1 };
    expect(jsonSubmissionFingerprint("POST", "/x", body)).not.toBe(
      jsonSubmissionFingerprint("PATCH", "/x", body)
    );
    expect(jsonSubmissionFingerprint("POST", "/x", body)).not.toBe(
      jsonSubmissionFingerprint("POST", "/y", body)
    );
    expect(jsonSubmissionFingerprint("POST", "/x", { a: 1, b: { d: 1, c: 2 } })).toBe(
      jsonSubmissionFingerprint("POST", "/x", { b: { c: 2, d: 1 }, a: 1 })
    );
  });
});

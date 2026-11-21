// @vitest-environment node
/** Invoked only by the guarded Python integration test; no standalone DB access. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { writeFileSync } from "node:fs";
import { NextRequest } from "next/server";

vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ cookies: async () => ({
  get: () => ({ value: process.env.MF25_TEST_TOKEN }),
}) }));

import { proxyMutation } from "@/lib/api-proxy";
import { IdempotentSubmitter } from "@/lib/idempotent-submission";

afterEach(() => vi.unstubAllGlobals());

if (!process.env.MF25_CONNECTED) {
  throw new Error("Run this integration test through the guarded Python acceptance harness");
}

describe("guarded PostgreSQL transport recovery", () => {
  it("replays one committed patient and audit after losing the response body", async () => {
    const base = process.env.BACKEND_API_URL!;
    expect(new URL(base).hostname === "127.0.0.1").toBe(true);
    const originalFetch = globalThis.fetch;
    const keys: string[] = [];
    let lose = true;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (!url.startsWith(base + "/api/v1/")) throw new Error("Unexpected integration target");
      keys.push((init!.headers as Record<string, string>)["Idempotency-Key"]);
      const response = await originalFetch(url, init);
      const bytes = await response.arrayBuffer(); // Backend has committed its replay record.
      if (lose && response.ok) {
        lose = false;
        return new Response(new ReadableStream({ start(c) { c.error(new TypeError("Injected lost response")); } }),
          { status: response.status, headers: response.headers });
      }
      return new Response(bytes, { status: response.status, headers: response.headers });
    }));
    const payload = {
      first_name: "MF25", last_name: process.env.MF25_PATIENT_SUFFIX,
      date_of_birth: "1990-01-01", sex: "unspecified", phone_number: "+1-555-0100",
    };
    const submitter = new IdempotentSubmitter();
    const send = (key: string) => proxyMutation(new NextRequest("http://localhost/api/patients", {
      method: "POST", body: JSON.stringify(payload), headers: { "Idempotency-Key": key },
    }), "/api/v1/patients", "POST");
    const first = await submitter.submit({ fingerprint: "one-synthetic-patient" }, send, () => "failed");
    expect(first).toMatchObject({ kind: "failure", status: 502, uncertain: true });
    expect(first.kind === "failure" && first.message).toContain("may have been saved");
    const retry = await submitter.submit<{ id: string }>({ fingerprint: "one-synthetic-patient" }, send, () => "failed");
    expect(retry.kind).toBe("success");
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
    if (retry.kind !== "success") throw new Error("Expected saved replay");
    writeFileSync(process.env.MF25_RESULT_PATH!, JSON.stringify({ patient_id: retry.data.id, same_key: true }));
  }, 30_000);
});

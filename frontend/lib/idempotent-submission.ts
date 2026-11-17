/**
 * Idempotency-Key lifecycle for one mutation hook instance (audit MF-04).
 *
 * The backend stores a successful response under `(Idempotency-Key, endpoint)`
 * and replays it, without re-running the operation, when the same key arrives
 * again with the same payload. A failed operation rolls back and stores
 * nothing. So resending the same key with the same payload is always safe;
 * sending a new key after an ambiguous failure is what can duplicate a side
 * effect. This class therefore keeps one key per logical submission:
 *
 * - **Identity.** A submission is identified by its operation and an
 *   equivalent payload: canonical JSON, or for uploads the form fields plus
 *   the SHA-256 of each file's bytes (computed with Web Crypto).
 * - **Unresolved submissions.** Every submission whose outcome is uncertain
 *   keeps its key in an in-memory map, so a later retry of it reuses that key
 *   even after other submissions were made. Uncertain means: transport failure
 *   (including abort and timeout), a 2xx whose body cannot be read, 5xx, 408,
 *   429, and 409 `idempotency_key_replay_in_progress`.
 * - **Resolution.** An entry is removed after success and after every other
 *   4xx. Those responses mean the request was not committed and needs a change
 *   (validation, conflict) or a different session (401/403).
 * - **Bound.** At most `unresolvedLimit` entries are kept. At the limit, a new
 *   submission is refused until an unresolved one is retried and resolved.
 *   Entries are never evicted.
 * - **One request at a time.** The in-flight slot is taken synchronously,
 *   before any asynchronous hashing. While it is held, an identical submission
 *   shares its result; a different or unreadable one is refused.
 * - **Fail closed without content hashing.** Without Web Crypto
 *   `crypto.subtle` (for example an insecure context), an upload's identity
 *   cannot be proven, so the upload is refused: no request, no key. A fresh
 *   key per attempt would let a retry after a lost response duplicate it.
 *
 * Nothing is retried automatically: the user resubmits. State lives only in
 * memory for the lifetime of the hook instance (one mounted component), so it
 * is discarded on unmount, navigation to login, or page reload. A reload
 * therefore loses recovery: the next submission gets a new key. Nothing is
 * written to localStorage, sessionStorage, cookies, or logs.
 */

import { isProxyTransportFailure } from "@/lib/transport-errors";
import { newIdempotencyKey } from "@/lib/idempotency-key";
import type { ApiErrorBody } from "@/lib/types";

export interface SubmissionFailure {
  kind: "failure";
  message: string;
  /** HTTP status, or null when no response was received or no request was sent. */
  status: number | null;
  /** True when the server may have committed; the key is kept for a retry. */
  uncertain: boolean;
}

export type SubmissionResult<T> = { kind: "success"; data: T } | SubmissionFailure | { kind: "busy" };

export type FailureDisposition = "retain" | "clear";

export interface SubmissionIdentity {
  fingerprint: string;
}

/** The runtime cannot compute the SHA-256 content identity an upload requires. */
export class UploadHashingUnavailableError extends Error {
  constructor() {
    super("Web Crypto SHA-256 is unavailable.");
    this.name = "UploadHashingUnavailableError";
  }
}

export const DEFAULT_UNRESOLVED_LIMIT = 8;

export const AMBIGUOUS_TRANSPORT_MESSAGE =
  "Network error. Your request may have been saved. Submit again without changes to retry safely.";
export const AMBIGUOUS_RESPONSE_MESSAGE =
  "The response could not be read. Your request may have been saved. Submit again without changes to confirm.";
export const UPLOAD_HASHING_UNAVAILABLE_MESSAGE =
  "Uploads need a browser and connection that support secure content hashing (Web Crypto over HTTPS or localhost), so a retry can be matched to the same file. Nothing was uploaded.";
export const UNRESOLVED_LIMIT_MESSAGE =
  "Earlier submissions on this form could not be confirmed. Submit one of them again without changes to resolve it before starting a new one.";
export const UNREADABLE_PAYLOAD_MESSAGE =
  "The selected file could not be read. Choose it again and resubmit.";

/** Decide whether an HTTP failure keeps the submission's key for a safe retry. */
export function dispositionForStatus(
  status: number,
  errorCode: string | undefined
): FailureDisposition {
  if (isProxyTransportFailure({ error_code: errorCode })) return "retain";
  if (status >= 500 || status === 408 || status === 429) return "retain";
  if (status === 409 && errorCode === "idempotency_key_replay_in_progress") return "retain";
  return "clear";
}

function sortKeys(_key: string, value: unknown): unknown {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return value;
  return Object.fromEntries(
    Object.entries(value as Record<string, unknown>).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
  );
}

/** Operation + canonical JSON payload. Equivalent bodies match regardless of key order. */
export function jsonSubmissionFingerprint(method: string, path: string, body: unknown): string {
  return `${method} ${path}\n${JSON.stringify(body, sortKeys) ?? ""}`;
}

async function sha256Hex(subtle: SubtleCrypto, file: File): Promise<string> {
  const digest = await subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Operation + ordered form fields, with each file identified by the SHA-256
 * of its bytes, its size and its MIME type. These are the file attributes the
 * backend fingerprints, so the client never splits or merges what the server
 * treats as one payload.
 *
 * Rejects with `UploadHashingUnavailableError` when `crypto.subtle` is absent,
 * and with the read error when a file cannot be read.
 */
export async function uploadSubmissionIdentity(
  path: string,
  form: FormData
): Promise<SubmissionIdentity> {
  const subtle = globalThis.crypto?.subtle;
  if (typeof subtle?.digest !== "function") throw new UploadHashingUnavailableError();
  const fields: unknown[] = [];
  for (const [name, value] of form.entries()) {
    fields.push(
      typeof value === "string"
        ? [name, "text", value]
        : [name, "file", await sha256Hex(subtle, value), value.size, value.type]
    );
  }
  return { fingerprint: `POST ${path}\n${JSON.stringify(fields)}` };
}

interface InFlight {
  identity: Promise<SubmissionIdentity>;
  result: Promise<SubmissionResult<unknown>>;
}

export class IdempotentSubmitter {
  /** fingerprint -> key, for submissions that are in flight or unresolved. */
  private readonly unresolved = new Map<string, string>();
  private inFlight: InFlight | null = null;

  constructor(private readonly unresolvedLimit: number = DEFAULT_UNRESOLVED_LIMIT) {}

  /** True while a submission (including its identity computation) is in progress. */
  get busy(): boolean {
    return this.inFlight !== null;
  }

  get unresolvedCount(): number {
    return this.unresolved.size;
  }

  /**
   * Send one attempt. `send` receives the key to put in `Idempotency-Key` and
   * must return the raw response. `fallbackMessage` supplies the message when
   * an error response has no readable `message`.
   */
  submit<T>(
    identity: SubmissionIdentity | Promise<SubmissionIdentity>,
    send: (idempotencyKey: string) => Promise<Response>,
    fallbackMessage: (status: number) => string
  ): Promise<SubmissionResult<T>> {
    const pendingIdentity = Promise.resolve(identity);
    const current = this.inFlight;
    if (current) return this.join<T>(current, pendingIdentity);

    const slot: InFlight = {
      identity: pendingIdentity,
      result: Promise.resolve({ kind: "busy" }),
    };
    slot.result = this.run(identity, send, fallbackMessage).finally(() => {
      if (this.inFlight === slot) this.inFlight = null;
    });
    this.inFlight = slot;
    return slot.result as Promise<SubmissionResult<T>>;
  }

  private async join<T>(
    current: InFlight,
    identity: Promise<SubmissionIdentity>
  ): Promise<SubmissionResult<T>> {
    try {
      const [mine, theirs] = await Promise.all([identity, current.identity]);
      if (mine.fingerprint === theirs.fingerprint) {
        return current.result as Promise<SubmissionResult<T>>;
      }
    } catch {
      // A payload without a provable identity never matches the in-flight one.
    }
    return { kind: "busy" };
  }

  /**
   * A synchronous identity (JSON) dispatches `send` in the same tick, as before
   * MF-04. A rejected identity ends the attempt before a key is allocated.
   */
  private run(
    identity: SubmissionIdentity | Promise<SubmissionIdentity>,
    send: (idempotencyKey: string) => Promise<Response>,
    fallbackMessage: (status: number) => string
  ): Promise<SubmissionResult<unknown>> {
    if (!(identity instanceof Promise)) return this.attempt(identity, send, fallbackMessage);
    return identity.then(
      (resolved) => this.attempt(resolved, send, fallbackMessage),
      (error: unknown): SubmissionResult<unknown> =>
        notSent(
          error instanceof UploadHashingUnavailableError
            ? UPLOAD_HASHING_UNAVAILABLE_MESSAGE
            : UNREADABLE_PAYLOAD_MESSAGE
        )
    );
  }

  private async attempt(
    identity: SubmissionIdentity,
    send: (idempotencyKey: string) => Promise<Response>,
    fallbackMessage: (status: number) => string
  ): Promise<SubmissionResult<unknown>> {
    let key = this.unresolved.get(identity.fingerprint);
    if (key === undefined) {
      if (this.unresolved.size >= this.unresolvedLimit) return notSent(UNRESOLVED_LIMIT_MESSAGE);
      key = newIdempotencyKey();
      this.unresolved.set(identity.fingerprint, key);
    }

    const resolve = () => this.unresolved.delete(identity.fingerprint);

    let response: Response;
    try {
      response = await send(key);
    } catch {
      return {
        kind: "failure",
        message: AMBIGUOUS_TRANSPORT_MESSAGE,
        status: null,
        uncertain: true,
      };
    }
    const body: unknown = await response.json().catch(() => null);

    if (response.ok) {
      if (body === null) {
        return {
          kind: "failure",
          message: AMBIGUOUS_RESPONSE_MESSAGE,
          status: response.status,
          uncertain: true,
        };
      }
      resolve();
      return { kind: "success", data: body };
    }

    const errorBody = body as Partial<ApiErrorBody> | null;
    const uncertain = body === null || dispositionForStatus(response.status, errorBody?.error_code) === "retain";
    if (!uncertain) resolve();
    return {
      kind: "failure",
      message: body === null ? AMBIGUOUS_RESPONSE_MESSAGE : errorBody?.message ?? fallbackMessage(response.status),
      status: response.status,
      uncertain,
    };
  }
}

function notSent(message: string): SubmissionFailure {
  return { kind: "failure", message, status: null, uncertain: false };
}

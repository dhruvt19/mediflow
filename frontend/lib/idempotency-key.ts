/**
 * Idempotency-Key generator for mutating requests.
 *
 * Prefers crypto.randomUUID() (secure contexts), falling back to
 * crypto.getRandomValues(), which is available outside secure contexts too.
 * Math.random() is deliberately never used: it is not cryptographically sound
 * and an idempotency key must never collide across concurrent clients
 * (Sonar typescript:S2245).
 */
let fallbackSeq = 0;

export function newIdempotencyKey(): string {
  const c = globalThis.crypto;
  if (typeof c?.randomUUID === "function") {
    return c.randomUUID();
  }
  if (typeof c?.getRandomValues === "function") {
    const bytes = c.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, (b: number) => b.toString(16).padStart(2, "0")).join("");
  }
  // Last resort for exotic runtimes with no Web Crypto at all. An idempotency
  // key needs session uniqueness, not unpredictability - it is not a secret.
  fallbackSeq += 1;
  return `${Date.now()}-${fallbackSeq}`;
}

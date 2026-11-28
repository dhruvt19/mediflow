/**
 * Content-Security-Policy with a per-request nonce (AUD-017).
 *
 * Scripts run only when they carry this request's nonce (Next.js applies it
 * to its own bootstrap scripts when it sees the policy on the request), and
 * `strict-dynamic` lets those trusted scripts load the app's chunks. Inline
 * styles stay allowed because Material UI (Emotion) and SweetAlert2 inject
 * `<style>` elements at runtime; style injection cannot execute script.
 *
 * Edge-runtime safe: no Node-only APIs.
 */

export interface CspOptions {
  /** `next dev` needs eval and a websocket for hot reload. */
  development?: boolean;
}

/** A fresh, unguessable nonce (128 random bits, base64). */
export function createNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

export function buildContentSecurityPolicy(nonce: string, options: CspOptions = {}): string {
  if (!/^[A-Za-z0-9+/=]{16,}$/.test(nonce)) {
    throw new Error("CSP nonce must be base64 of at least 16 characters.");
  }
  const scriptSources = [`'self'`, `'nonce-${nonce}'`, `'strict-dynamic'`];
  const connectSources = [`'self'`];
  if (options.development) {
    scriptSources.push(`'unsafe-eval'`);
    connectSources.push("ws:", "wss:");
  }
  const directives: Record<string, string[]> = {
    "default-src": [`'self'`],
    "script-src": scriptSources,
    "style-src": [`'self'`, `'unsafe-inline'`],
    "img-src": [`'self'`, "data:", "blob:"],
    "font-src": [`'self'`, "data:"],
    "connect-src": connectSources,
    "object-src": [`'none'`],
    "base-uri": [`'self'`],
    "form-action": [`'self'`],
    "frame-ancestors": [`'none'`],
    "frame-src": [`'none'`],
    "worker-src": [`'self'`],
    "manifest-src": [`'self'`],
  };
  const policy = Object.entries(directives).map(
    ([directive, sources]) => `${directive} ${sources.join(" ")}`
  );
  if (!options.development) policy.push("upgrade-insecure-requests");
  return policy.join("; ");
}

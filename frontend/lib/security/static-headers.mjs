/**
 * Browser security headers sent on every response (AUD-017).
 *
 * Plain JavaScript so `next.config.mjs` can import it; the per-request
 * Content-Security-Policy (which needs a fresh nonce) is built in
 * `lib/security/csp.ts` and applied by `proxy.ts`.
 *
 * @type {ReadonlyArray<{ key: string; value: string }>}
 */
export const STATIC_SECURITY_HEADERS = Object.freeze([
  // Never let a browser guess a different content type for a response.
  { key: "X-Content-Type-Options", value: "nosniff" },
  // Clickjacking: the app is never framed (CSP frame-ancestors says the same
  // for browsers that support it; this covers older ones).
  { key: "X-Frame-Options", value: "DENY" },
  // URLs carry patient and record ids: never send them to another origin.
  { key: "Referrer-Policy", value: "same-origin" },
  // No page needs these device capabilities.
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()",
  },
  // Isolate the browsing context from cross-origin windows and embeds.
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Cross-Origin-Resource-Policy", value: "same-origin" },
  { key: "X-DNS-Prefetch-Control", value: "off" },
]);

/**
 * HSTS for responses served over HTTPS (browsers ignore it over plain HTTP,
 * and sending it on localhost would only confuse local development).
 */
export const HSTS_HEADER = Object.freeze({
  key: "Strict-Transport-Security",
  value: "max-age=63072000; includeSubDomains",
});

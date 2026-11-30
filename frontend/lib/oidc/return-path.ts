/**
 * Open-redirect guard for the page a user returns to after signing in.
 *
 * Only a same-origin relative path to an application page is accepted:
 * it must start with a single `/`, contain no backslash or control
 * character, and still resolve to this origin once a URL parser has
 * normalised it (so `/\evil.example`, `/%09/evil.example` tricks and
 * absolute URLs fall back). BFF routes (`/api/...`) and build assets are no
 * return target either. Anything else yields `/dashboard`.
 *
 * Edge-runtime safe: no Node-only APIs.
 */

export const DEFAULT_RETURN_PATH = "/dashboard";

const MAX_RETURN_PATH_LENGTH = 512;
const PARSE_BASE = "http://return-path.invalid";
/** Control characters and backslashes: URL parsers drop or reinterpret them. */
const UNSAFE_CHARACTERS = /[\u0000-\u001f\u007f\\]/;

export function safeReturnPath(value: unknown): string {
  if (typeof value !== "string" || value.length === 0 || value.length > MAX_RETURN_PATH_LENGTH) {
    return DEFAULT_RETURN_PATH;
  }
  if (!value.startsWith("/") || value.startsWith("//") || UNSAFE_CHARACTERS.test(value)) {
    return DEFAULT_RETURN_PATH;
  }
  let url: URL;
  try {
    url = new URL(value, PARSE_BASE);
  } catch {
    return DEFAULT_RETURN_PATH;
  }
  if (url.origin !== PARSE_BASE) return DEFAULT_RETURN_PATH;
  const path = url.pathname;
  if (path === "/api" || path.startsWith("/api/") || path.startsWith("/_next/")) {
    return DEFAULT_RETURN_PATH;
  }
  return `${path}${url.search}${url.hash}`;
}

/**
 * Cross-site request protection for the BFF's state-changing routes (AUD-017).
 *
 * The session cookie is `SameSite=Lax`, which already stops most cross-site
 * POSTs, but Lax is a browser default with known gaps (top-level navigations,
 * same-site subdomains, old browsers). Every mutating `/api/*` request must
 * therefore prove it came from this application's own pages:
 *
 * 1. `Sec-Fetch-Site`, when the browser sends it, must be `same-origin`
 *    (or `none`, a user-typed request). `same-site` is refused too: a
 *    sibling subdomain is a different application.
 * 2. `Origin` (or, failing that, the `Referer`'s origin) must be the origin
 *    the request was addressed to, or one listed in `MEDIFLOW_ALLOWED_ORIGINS`.
 *    A mutation carrying neither is refused: browsers always send `Origin` on
 *    POST/PATCH/DELETE, so only a non-browser client omits both.
 *
 * Edge-runtime safe: no Node-only APIs.
 */

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export interface OriginCheckInput {
  method: string;
  /** Request headers (case-insensitive lookup). */
  headers: Headers;
  /** The origin this server was addressed as, e.g. `http://127.0.0.1:3000`. */
  requestOrigin: string;
  /** Extra origins allowed to call the BFF (e.g. the public HTTPS name). */
  allowedOrigins?: readonly string[];
}

export type OriginVerdict =
  | { allowed: true }
  | { allowed: false; reason: "cross_site_fetch" | "origin_mismatch" | "origin_missing" };

function normalise(origin: string): string | null {
  try {
    const url = new URL(origin);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return url.origin;
  } catch {
    return null;
  }
}

/** The origin a request was addressed to, honouring a TLS-terminating proxy. */
export function addressedOrigin(headers: Headers, fallbackOrigin: string): string {
  const host = headers.get("x-forwarded-host")?.split(",")[0]?.trim() || headers.get("host");
  if (!host) return fallbackOrigin;
  const forwardedProto = headers.get("x-forwarded-proto")?.split(",")[0]?.trim();
  const protocol = forwardedProto || new URL(fallbackOrigin).protocol.replace(":", "");
  return normalise(`${protocol}://${host}`) ?? fallbackOrigin;
}

export function parseAllowedOrigins(raw: string | undefined): string[] {
  return (raw ?? "")
    .split(",")
    .map((item) => normalise(item.trim()))
    .filter((item): item is string => item !== null);
}

export function checkMutationOrigin(input: OriginCheckInput): OriginVerdict {
  if (SAFE_METHODS.has(input.method.toUpperCase())) return { allowed: true };

  const fetchSite = input.headers.get("sec-fetch-site");
  if (fetchSite && fetchSite !== "same-origin" && fetchSite !== "none") {
    return { allowed: false, reason: "cross_site_fetch" };
  }

  const claimed = input.headers.get("origin");
  let source: string | null = null;
  if (claimed && claimed !== "null") {
    source = normalise(claimed);
  } else {
    const referer = input.headers.get("referer");
    source = referer ? normalise(referer) : null;
  }
  if (!source) return { allowed: false, reason: "origin_missing" };

  const expected = new Set<string>([input.requestOrigin, ...(input.allowedOrigins ?? [])]);
  return expected.has(source) ? { allowed: true } : { allowed: false, reason: "origin_mismatch" };
}

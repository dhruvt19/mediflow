/**
 * One single sign-on attempt, from `/api/auth/oidc/start` to the callback.
 *
 * The start route generates a `state` (CSRF binding of the callback to this
 * browser), a `nonce` (binds the ID token to this attempt; the API checks
 * it) and a PKCE code verifier (only its S256 challenge leaves the server).
 * They travel in one short-lived cookie that is httpOnly, `SameSite=Lax`
 * (sent on the identity provider's top-level redirect back), `Secure` in
 * production, scoped to `/api/auth/oidc`, and HMAC-SHA256 signed with
 * `OIDC_STATE_SECRET`, so a forged or edited cookie is refused. The callback
 * clears it whatever the outcome, so each attempt can complete only once.
 */
import "server-only";

import { createHash, createHmac, randomBytes, timingSafeEqual } from "node:crypto";

import { safeReturnPath } from "@/lib/oidc/return-path";

export const OIDC_FLOW_COOKIE = "mediflow_oidc_flow";
export const OIDC_FLOW_COOKIE_PATH = "/api/auth/oidc";
/** Time allowed between leaving for the identity provider and coming back. */
export const OIDC_FLOW_MAX_AGE_SECONDS = 600;

const SIGNATURE_CONTEXT = "mediflow.oidc.flow.v1";
const MAX_COOKIE_LENGTH = 4096;

export interface OidcFlow {
  state: string;
  nonce: string;
  /** PKCE code verifier (RFC 7636): 43 characters of base64url. */
  verifier: string;
  /** Same-origin path to open after signing in (already validated). */
  returnTo: string;
  /** Epoch milliseconds after which the attempt is refused. */
  expiresAt: number;
}

/** `bytes` of CSPRNG output as base64url (32 bytes give 43 characters). */
export function randomToken(bytes = 32): string {
  return randomBytes(bytes).toString("base64url");
}

/** The S256 PKCE challenge: base64url(SHA-256(verifier)). */
export function pkceChallenge(verifier: string): string {
  return createHash("sha256").update(verifier, "ascii").digest("base64url");
}

export function newFlow(returnTo: string, now: number = Date.now()): OidcFlow {
  return {
    state: randomToken(),
    nonce: randomToken(),
    verifier: randomToken(),
    returnTo: safeReturnPath(returnTo),
    expiresAt: now + OIDC_FLOW_MAX_AGE_SECONDS * 1000,
  };
}

function signature(payload: string, secret: string): Buffer {
  return createHmac("sha256", secret).update(`${SIGNATURE_CONTEXT}.${payload}`).digest();
}

/** Constant-time comparison of two strings. */
export function sameSecret(left: string, right: string): boolean {
  const a = Buffer.from(left, "utf8");
  const b = Buffer.from(right, "utf8");
  return a.length === b.length && timingSafeEqual(a, b);
}

/** The cookie value: base64url(JSON) + "." + base64url(HMAC). Signed, not encrypted. */
export function sealFlow(flow: OidcFlow, secret: string): string {
  const payload = Buffer.from(JSON.stringify(flow), "utf8").toString("base64url");
  return `${payload}.${signature(payload, secret).toString("base64url")}`;
}

function isToken(value: unknown): value is string {
  return typeof value === "string" && /^[A-Za-z0-9_-]{43,128}$/.test(value);
}

/** The flow in a cookie value, or `null` when it is missing, forged, malformed or expired. */
export function openFlow(value: string | undefined, secret: string, now: number = Date.now()): OidcFlow | null {
  if (!value || value.length > MAX_COOKIE_LENGTH) return null;
  const parts = value.split(".");
  if (parts.length !== 2 || !parts[0] || !parts[1]) return null;
  const [payload, mac] = parts;
  const expected = signature(payload, secret);
  const presented = Buffer.from(mac, "base64url");
  if (presented.length !== expected.length || !timingSafeEqual(presented, expected)) return null;
  let flow: Partial<OidcFlow>;
  try {
    flow = JSON.parse(Buffer.from(payload, "base64url").toString("utf8")) as Partial<OidcFlow>;
  } catch {
    return null;
  }
  if (!flow || typeof flow !== "object" || !isToken(flow.state) || !isToken(flow.nonce) ||
      !isToken(flow.verifier) || typeof flow.expiresAt !== "number" || flow.expiresAt <= now) {
    return null;
  }
  return {
    state: flow.state,
    nonce: flow.nonce,
    verifier: flow.verifier,
    returnTo: safeReturnPath(flow.returnTo),
    expiresAt: flow.expiresAt,
  };
}

export interface FlowCookieOptions {
  httpOnly: true;
  sameSite: "lax";
  secure: boolean;
  path: string;
  maxAge: number;
}

/** Attributes of the flow cookie; `maxAge: 0` clears it. */
export function flowCookieOptions(maxAge: number = OIDC_FLOW_MAX_AGE_SECONDS): FlowCookieOptions {
  return {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: OIDC_FLOW_COOKIE_PATH,
    maxAge,
  };
}

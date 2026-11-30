/**
 * Single sign-on client settings for the BFF (AUD-038), read from server-side
 * environment variables only (never `NEXT_PUBLIC_*`):
 *
 * - `OIDC_ISSUER`        identity provider issuer; its discovery document is
 *                        `<issuer>/.well-known/openid-configuration`
 * - `OIDC_CLIENT_ID`     the BFF's client id at the identity provider
 * - `OIDC_CLIENT_SECRET` optional; sent to the token endpoint when set
 * - `OIDC_REDIRECT_URI`  absolute URL of `/api/auth/oidc/callback`
 * - `OIDC_STATE_SECRET`  at least 32 characters; signs the short-lived flow cookie
 *
 * Single sign-on is offered only when all required values are present and
 * safe. The API needs `OIDC_ENABLED=true` with the same issuer and client id.
 */
import "server-only";

export interface OidcClientConfig {
  issuer: string;
  clientId: string;
  clientSecret: string | null;
  redirectUri: string;
  stateSecret: string;
}

export const MIN_STATE_SECRET_LENGTH = 32;

function isLoopback(hostname: string): boolean {
  return hostname === "localhost" || hostname === "127.0.0.1" || hostname === "[::1]";
}

/** `https`, or `http` for a loopback development host only. */
export function isTrustedUrl(value: string): boolean {
  try {
    const url = new URL(value);
    if (url.username || url.password) return false;
    return url.protocol === "https:" || (url.protocol === "http:" && isLoopback(url.hostname));
  } catch {
    return false;
  }
}

function setting(env: NodeJS.ProcessEnv, name: string): string | null {
  const value = env[name]?.trim();
  return value ? value : null;
}

/** The SSO client configuration, or `null` when single sign-on is not (fully) configured. */
export function readOidcConfig(env: NodeJS.ProcessEnv = process.env): OidcClientConfig | null {
  const issuer = setting(env, "OIDC_ISSUER");
  const clientId = setting(env, "OIDC_CLIENT_ID");
  const redirectUri = setting(env, "OIDC_REDIRECT_URI");
  const stateSecret = setting(env, "OIDC_STATE_SECRET");
  if (!issuer || !clientId || !redirectUri || !stateSecret) return null;
  if (!isTrustedUrl(issuer) || !isTrustedUrl(redirectUri)) return null;
  if (stateSecret.length < MIN_STATE_SECRET_LENGTH) return null;
  return { issuer, clientId, clientSecret: setting(env, "OIDC_CLIENT_SECRET"), redirectUri, stateSecret };
}

/** Server-side check for the login page: offer single sign-on or not. */
export function isSingleSignOnConfigured(): boolean {
  return readOidcConfig() !== null;
}

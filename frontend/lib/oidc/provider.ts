/**
 * Server-side calls to the identity provider: OpenID Connect discovery and
 * the token endpoint. Nothing here runs in the browser.
 *
 * - Discovery (`<issuer>/.well-known/openid-configuration`) is fetched with a
 *   deadline and cached for an hour. The document must name exactly the
 *   configured issuer (OIDC Discovery 4.3), and its endpoints must be https.
 * - The authorization code is redeemed with the PKCE verifier and, when
 *   `OIDC_CLIENT_SECRET` is set, HTTP Basic client authentication (or
 *   `client_secret_post` when the provider supports only that).
 *
 * Redirects are never followed, and errors carry no response content.
 */
import "server-only";

import { isTrustedUrl, type OidcClientConfig } from "@/lib/oidc/config";
import { boundedFetch } from "@/lib/request-transport";

export interface ProviderMetadata {
  issuer: string;
  authorizationEndpoint: string;
  tokenEndpoint: string;
  tokenEndpointAuthMethods: readonly string[];
}

/** A failed call to the identity provider. `step` is a fixed code, never response text. */
export class OidcProviderError extends Error {
  constructor(readonly step: "discovery" | "token") {
    super(`The identity provider ${step} request failed.`);
    this.name = "OidcProviderError";
  }
}

const DISCOVERY_TTL_MS = 60 * 60 * 1000;
const PROVIDER_TIMEOUT_MS = 10_000;
const MAX_PROVIDER_RESPONSE_CHARS = 256 * 1024;
const MAX_ID_TOKEN_LENGTH = 16_384;

const metadataCache = new Map<string, { expiresAt: number; metadata: ProviderMetadata }>();

/** Forget cached discovery documents (tests, or after a provider change). */
export function clearProviderMetadataCache(): void {
  metadataCache.clear();
}

async function readJsonObject(response: Response, step: OidcProviderError["step"]): Promise<Record<string, unknown>> {
  let text: string;
  try {
    text = await response.text();
  } catch {
    throw new OidcProviderError(step);
  }
  if (!response.ok || text.length > MAX_PROVIDER_RESPONSE_CHARS) throw new OidcProviderError(step);
  try {
    const value: unknown = JSON.parse(text);
    if (!value || typeof value !== "object" || Array.isArray(value)) throw new OidcProviderError(step);
    return value as Record<string, unknown>;
  } catch {
    throw new OidcProviderError(step);
  }
}

function stringList(value: unknown): string[] | null {
  return Array.isArray(value) && value.every((item) => typeof item === "string") ? value : null;
}

function parseMetadata(document: Record<string, unknown>, issuer: string): ProviderMetadata {
  const { authorization_endpoint: authorization, token_endpoint: token } = document;
  if (document.issuer !== issuer || typeof authorization !== "string" || typeof token !== "string" ||
      !isTrustedUrl(authorization) || !isTrustedUrl(token)) {
    throw new OidcProviderError("discovery");
  }
  const responseTypes = stringList(document.response_types_supported);
  const challengeMethods = stringList(document.code_challenge_methods_supported);
  // Absent lists are allowed (Cognito omits the PKCE one); a list that rules us out is not.
  if ((responseTypes && !responseTypes.includes("code")) || (challengeMethods && !challengeMethods.includes("S256"))) {
    throw new OidcProviderError("discovery");
  }
  return {
    issuer,
    authorizationEndpoint: authorization,
    tokenEndpoint: token,
    tokenEndpointAuthMethods: stringList(document.token_endpoint_auth_methods_supported) ?? [],
  };
}

/** The provider's endpoints from its discovery document (cached). */
export async function discoverProvider(issuer: string, now: number = Date.now()): Promise<ProviderMetadata> {
  const cached = metadataCache.get(issuer);
  if (cached && cached.expiresAt > now) return cached.metadata;
  const url = `${issuer.replace(/\/+$/, "")}/.well-known/openid-configuration`;
  let response: Response;
  try {
    response = await boundedFetch(url, {
      method: "GET", headers: { Accept: "application/json" }, cache: "no-store", redirect: "error",
    }, PROVIDER_TIMEOUT_MS);
  } catch {
    throw new OidcProviderError("discovery");
  }
  const metadata = parseMetadata(await readJsonObject(response, "discovery"), issuer);
  metadataCache.set(issuer, { expiresAt: now + DISCOVERY_TTL_MS, metadata });
  return metadata;
}

/** RFC 6749 2.3.1: client id and secret are form-encoded before Basic encoding. */
function basicCredentials(clientId: string, secret: string): string {
  const encode = (value: string) => encodeURIComponent(value).replace(/%20/g, "+");
  return `Basic ${Buffer.from(`${encode(clientId)}:${encode(secret)}`, "utf8").toString("base64")}`;
}

export interface CodeRedemption {
  code: string;
  verifier: string;
  signal?: AbortSignal;
}

/** Exchange the authorization code for the ID token (the other tokens are discarded). */
export async function redeemAuthorizationCode(
  provider: ProviderMetadata, config: OidcClientConfig, redemption: CodeRedemption
): Promise<string> {
  const form = new URLSearchParams({
    grant_type: "authorization_code",
    code: redemption.code,
    redirect_uri: config.redirectUri,
    client_id: config.clientId,
    code_verifier: redemption.verifier,
  });
  const headers: Record<string, string> = {
    "Content-Type": "application/x-www-form-urlencoded",
    Accept: "application/json",
  };
  if (config.clientSecret) {
    const methods = provider.tokenEndpointAuthMethods;
    if (methods.length === 0 || methods.includes("client_secret_basic")) {
      headers.Authorization = basicCredentials(config.clientId, config.clientSecret);
    } else {
      form.set("client_secret", config.clientSecret);
    }
  }
  let response: Response;
  try {
    response = await boundedFetch(provider.tokenEndpoint, {
      method: "POST", headers, body: form.toString(), cache: "no-store", redirect: "error",
      signal: redemption.signal,
    }, PROVIDER_TIMEOUT_MS);
  } catch {
    throw new OidcProviderError("token");
  }
  const body = await readJsonObject(response, "token");
  const idToken = body.id_token;
  if (typeof idToken !== "string" || !idToken || idToken.length > MAX_ID_TOKEN_LENGTH) {
    throw new OidcProviderError("token");
  }
  return idToken;
}

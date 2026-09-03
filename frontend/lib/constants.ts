/**
 * Shared constants that must be importable from both Node.js (Server
 * Components, Route Handlers) and the Edge runtime (middleware) without
 * pulling in any Node-only APIs.
 */

export const SESSION_COOKIE_NAME = "mediflow_access_token";

export const PROTECTED_ROUTE_PREFIXES = ["/dashboard"] as const;

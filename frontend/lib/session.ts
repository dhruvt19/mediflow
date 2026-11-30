/**
 * Server-only helpers for resolving the current session. The access token
 * lives in an httpOnly cookie set by `app/api/auth/login/route.ts` and is
 * never read from client-side JavaScript.
 */

import "server-only";

import { cookies } from "next/headers";
import { cache } from "react";

import { backendFetch, readBackendJson } from "@/lib/backend";
import { SESSION_COOKIE_NAME } from "@/lib/constants";

import { BackendTransportError } from "@/lib/transport-errors";

export type UserRole = "doctor" | "admin";

export interface CurrentUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export async function getSessionToken(): Promise<string | undefined> {
  const store = await cookies();
  return store.get(SESSION_COOKIE_NAME)?.value;
}

/**
 * Resolve the current user by asking the backend to validate the session
 * token — the frontend never trusts the token's contents on its own, the
 * backend remains the single source of truth for authentication state.
 */
async function fetchCurrentUser(): Promise<CurrentUser | null> {
  const token = await getSessionToken();
  if (!token) {
    return null;
  }

  const response = await backendFetch("/api/v1/users/me", {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });

  if (response.status === 401 || response.status === 403) {
    await response.body?.cancel().catch(() => undefined);
    return null;
  }
  if (!response.ok) {
    await response.body?.cancel().catch(() => undefined);
    throw new BackendTransportError("unavailable");
  }
  const body = await readBackendJson(response);
  if (!body || typeof body !== "object") throw new BackendTransportError("invalid_response");
  const user = body as Partial<CurrentUser>;
  if (typeof user.id !== "string" || typeof user.email !== "string" ||
      typeof user.full_name !== "string" || !["admin", "doctor"].includes(user.role ?? "") ||
      typeof user.is_active !== "boolean" || typeof user.created_at !== "string") {
    throw new BackendTransportError("invalid_response");
  }
  return user as CurrentUser;
}

/**
 * The current user, fetched at most once per server request (AUD-044).
 *
 * The dashboard layout and the page both need the user; without the cache
 * every navigation asked the backend for `/users/me` twice. React's `cache`
 * is scoped to one request, so a session is never shared across requests.
 */
export const getCurrentUser = cache(fetchCurrentUser);

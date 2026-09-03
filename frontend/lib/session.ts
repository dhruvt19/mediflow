/**
 * Server-only helpers for resolving the current session. The access token
 * lives in an httpOnly cookie set by `app/api/auth/login/route.ts` and is
 * never read from client-side JavaScript.
 */

import "server-only";

import { cookies } from "next/headers";

import { backendFetch } from "@/lib/backend";
import { SESSION_COOKIE_NAME } from "@/lib/constants";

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
export async function getCurrentUser(): Promise<CurrentUser | null> {
  const token = await getSessionToken();
  if (!token) {
    return null;
  }

  const response = await backendFetch("/api/v1/users/me", {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });

  if (!response.ok) {
    return null;
  }

  return (await response.json()) as CurrentUser;
}

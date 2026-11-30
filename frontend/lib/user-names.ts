/**
 * Server-only helper: resolve staff display names for user IDs shown on a page
 * (assigned doctor, audit actor), so the UI does not show raw IDs.
 *
 * The backend has no per-user lookup; its user directory (`GET /users`) is
 * admin-only and lists active accounts. So:
 *
 * - the viewer's own name is always known;
 * - an administrator gets every active account's name;
 * - anyone else, and any ID the directory does not list (a deactivated
 *   account), stays unresolved and the caller shows its short ID instead.
 *
 * Names are never guessed, and a failed directory request only means fewer
 * names, never an error on the page.
 */

import "server-only";

import { apiGet } from "@/lib/api";
import type { Page, UserRoleValue, UserSummary } from "@/lib/types";

/** The backend's maximum page size for `GET /users`. */
const USERS_PER_REQUEST = 100;
/** Upper bound on directory requests for one page render (1,000 accounts). */
const MAX_DIRECTORY_REQUESTS = 10;

export type NameViewer = Pick<UserSummary, "id" | "role" | "full_name">;

export interface ResolveUserNamesOptions {
  /** Only list accounts with this role (for example the doctor on a visit). */
  role?: UserRoleValue;
}

/**
 * Display names for `userIds`, keyed by ID. IDs that cannot be resolved are
 * absent from the map.
 *
 * Directory pages are read only until every requested ID is found, so a page
 * that mentions a handful of staff usually costs one request.
 */
export async function resolveUserNames(
  viewer: NameViewer,
  userIds: Iterable<string | null | undefined>,
  options: ResolveUserNamesOptions = {}
): Promise<Map<string, string>> {
  const wanted = new Set<string>();
  for (const id of userIds) if (id) wanted.add(id);

  const names = new Map<string, string>();
  if (wanted.delete(viewer.id)) names.set(viewer.id, viewer.full_name);
  if (wanted.size === 0 || viewer.role !== "admin") return names;

  for (let request = 0; request < MAX_DIRECTORY_REQUESTS && wanted.size > 0; request += 1) {
    const result = await apiGet<Page<UserSummary>>("/api/v1/users", {
      role: options.role,
      limit: USERS_PER_REQUEST,
      offset: request * USERS_PER_REQUEST,
    });
    if (!result.ok || !result.data) break;
    for (const user of result.data.items) {
      if (wanted.delete(user.id)) names.set(user.id, user.full_name);
    }
    const listed = request * USERS_PER_REQUEST + result.data.items.length;
    if (result.data.items.length === 0 || listed >= result.data.total) break;
  }
  return names;
}

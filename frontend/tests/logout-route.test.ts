/**
 * AUD-041: signing out revokes the token on the backend and always clears
 * the cookie, even when the backend cannot be reached.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const { backend } = vi.hoisted(() => ({ backend: vi.fn() }));

vi.mock("server-only", () => ({}));
vi.mock("@/lib/backend", async (original) => ({
  ...(await original<typeof import("@/lib/backend")>()),
  backendFetch: backend,
}));

import { POST } from "@/app/api/auth/logout/route";
import { SESSION_COOKIE_NAME } from "@/lib/constants";

function logoutRequest(token?: string) {
  return new NextRequest("http://127.0.0.1:3000/api/auth/logout", {
    method: "POST",
    headers: token ? { cookie: `${SESSION_COOKIE_NAME}=${token}` } : {},
  });
}

function cookieCleared(response: Response): boolean {
  const header = response.headers.get("set-cookie") ?? "";
  return header.includes(`${SESSION_COOKIE_NAME}=`) && /Max-Age=0|Expires=Thu, 01 Jan 1970/i.test(header);
}

beforeEach(() => {
  backend.mockReset();
});

describe("POST /api/auth/logout", () => {
  it("revokes the token on the backend, then clears the cookie", async () => {
    backend.mockResolvedValue(new Response(null, { status: 204 }));

    const response = await POST(logoutRequest("token-123"));

    expect(backend).toHaveBeenCalledWith(
      "/api/v1/auth/logout",
      expect.objectContaining({
        method: "POST",
        headers: { Authorization: "Bearer token-123" },
      })
    );
    expect(await response.json()).toEqual({ ok: true, revoked: true });
    expect(cookieCleared(response)).toBe(true);
  });

  it("still signs the browser out when the backend is unreachable", async () => {
    backend.mockImplementation(async () => {
      throw new TypeError("fetch failed: connection refused");
    });

    const response = await POST(logoutRequest("token-123"));

    expect(await response.json()).toEqual({ ok: true, revoked: false });
    expect(cookieCleared(response)).toBe(true);
  });

  it("does not call the backend without a session", async () => {
    const response = await POST(logoutRequest());

    expect(backend).not.toHaveBeenCalled();
    expect(response.status).toBe(200);
  });
});

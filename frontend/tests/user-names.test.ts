/**
 * Staff names instead of raw user IDs (assigned doctor, audit actor).
 *
 * The user directory is admin-only, so the helper must never call it for a
 * doctor, must stop paging once every requested ID is found, and must treat a
 * failed request as "fewer names", never as an error.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiGet } = vi.hoisted(() => ({ apiGet: vi.fn() }));

vi.mock("server-only", () => ({}));
vi.mock("@/lib/api", () => ({ apiGet }));

import { resolveUserNames } from "@/lib/user-names";

const ADMIN = { id: "admin-1", role: "admin" as const, full_name: "Admin One" };
const DOCTOR = { id: "doc-1", role: "doctor" as const, full_name: "Dr. Mehta" };

function directory(users: { id: string; full_name: string }[], total = users.length) {
  return { ok: true, status: 200, error: null, data: { items: users, total, limit: 100, offset: 0 } };
}

function staff(count: number, prefix = "u") {
  return Array.from({ length: count }, (_, i) => ({ id: `${prefix}-${i}`, full_name: `Staff ${i}` }));
}

beforeEach(() => {
  apiGet.mockReset();
});

describe("resolveUserNames", () => {
  it("knows the viewer's own name without asking the backend", async () => {
    const names = await resolveUserNames(DOCTOR, [DOCTOR.id]);

    expect(apiGet).not.toHaveBeenCalled();
    expect(names.get(DOCTOR.id)).toBe("Dr. Mehta");
  });

  it("never reads the admin-only directory for a doctor", async () => {
    const names = await resolveUserNames(DOCTOR, ["doc-2", DOCTOR.id]);

    expect(apiGet).not.toHaveBeenCalled();
    expect(names.has("doc-2")).toBe(false);
    expect(names.get(DOCTOR.id)).toBe("Dr. Mehta");
  });

  it("resolves an admin's request in one call, passing the role filter", async () => {
    apiGet.mockResolvedValue(directory([{ id: "doc-2", full_name: "Dr. Rao" }]));

    const names = await resolveUserNames(ADMIN, ["doc-2", null, "doc-2"], { role: "doctor" });

    expect(apiGet).toHaveBeenCalledTimes(1);
    expect(apiGet).toHaveBeenCalledWith("/api/v1/users", { role: "doctor", limit: 100, offset: 0 });
    expect(names.get("doc-2")).toBe("Dr. Rao");
  });

  it("pages only until every requested ID is found", async () => {
    apiGet
      .mockResolvedValueOnce(directory(staff(100, "a"), 250))
      .mockResolvedValueOnce(directory([{ id: "late", full_name: "Late Hire" }], 250));

    const names = await resolveUserNames(ADMIN, ["a-5", "late"]);

    expect(apiGet).toHaveBeenCalledTimes(2);
    expect(apiGet.mock.calls[1][1]).toMatchObject({ offset: 100 });
    expect(names.get("a-5")).toBe("Staff 5");
    expect(names.get("late")).toBe("Late Hire");
  });

  it("stops at the end of the directory and leaves unlisted IDs unresolved", async () => {
    apiGet.mockResolvedValue(directory(staff(3), 3));

    const names = await resolveUserNames(ADMIN, ["deactivated"]);

    expect(apiGet).toHaveBeenCalledTimes(1);
    expect(names.has("deactivated")).toBe(false);
  });

  it("treats a failed directory request as no names, not an error", async () => {
    apiGet.mockResolvedValue({ ok: false, status: 503, data: null, error: { message: "down" } });

    const names = await resolveUserNames(ADMIN, ["doc-2", ADMIN.id]);

    expect(names.has("doc-2")).toBe(false);
    expect(names.get(ADMIN.id)).toBe("Admin One");
  });
});

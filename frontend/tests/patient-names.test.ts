/**
 * AUD-044: a page's patient names come from one batched request, not one
 * request per row.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiGet } = vi.hoisted(() => ({ apiGet: vi.fn() }));

vi.mock("server-only", () => ({}));
vi.mock("@/lib/api", () => ({ apiGet }));

import { resolvePatientNames } from "@/lib/patient-names";

function page(ids: string[]) {
  return {
    ok: true,
    status: 200,
    error: null,
    data: { items: ids.map((id) => ({ id, first_name: "Asha", last_name: `Rao-${id}` })) },
  };
}

beforeEach(() => {
  apiGet.mockReset();
});

describe("resolvePatientNames", () => {
  it("asks once for the whole page, de-duplicating repeated patients", async () => {
    apiGet.mockImplementation(async (path: string) =>
      page(new URL(path, "http://x").searchParams.getAll("ids"))
    );

    const names = await resolvePatientNames(["a", "b", "a", "c"]);

    expect(apiGet).toHaveBeenCalledTimes(1);
    const query = new URL(apiGet.mock.calls[0][0], "http://x").searchParams.getAll("ids");
    expect(query).toEqual(["a", "b", "c"]);
    expect(names.get("b")).toBe("Rao-b, Asha");
  });

  it("splits more than 100 patients into bounded requests", async () => {
    apiGet.mockImplementation(async (path: string) =>
      page(new URL(path, "http://x").searchParams.getAll("ids"))
    );
    const ids = Array.from({ length: 150 }, (_, i) => `p-${i}`);

    const names = await resolvePatientNames(ids);

    expect(apiGet).toHaveBeenCalledTimes(2);
    expect(names.size).toBe(150);
  });

  it("leaves names out rather than inventing them when the lookup fails", async () => {
    apiGet.mockResolvedValue({ ok: false, status: 503, data: null, error: { message: "down" } });

    const names = await resolvePatientNames(["a"]);

    expect(names.size).toBe(0);
  });
});

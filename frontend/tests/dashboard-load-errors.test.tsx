/**
 * AUD-030: a dashboard panel whose request failed shows a load error with a
 * retry, never the "nothing here" empty state.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

const { apiGet } = vi.hoisted(() => ({ apiGet: vi.fn() }));

vi.mock("server-only", () => ({}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/dashboard",
}));
vi.mock("@/lib/session", () => ({
  getCurrentUser: async () => ({ id: "u-1", role: "admin", full_name: "MediFlow Administrator" }),
}));
vi.mock("@/lib/api", () => ({ apiGet }));
vi.mock("@/lib/patient-names", () => ({ resolvePatientNames: async () => new Map() }));

import DashboardPage from "@/app/dashboard/page";

const EMPTY_PAGE = { items: [], total: 0, limit: 6, offset: 0 };
const ok = (data: unknown) => ({ ok: true, status: 200, data, error: null });
const failed = (status: number, message: string) => ({
  ok: false,
  status,
  data: null,
  error: { error_code: "upstream_error", message },
});

afterEach(() => {
  cleanup();
  apiGet.mockReset();
});

describe("dashboard panels (AUD-030)", () => {
  it("a failed panel says it could not load, not that it is empty", async () => {
    apiGet.mockImplementation(async (path: string, params?: Record<string, unknown>) => {
      if (path === "/api/v1/encounters" && params?.status_filter === "in_progress") {
        return failed(503, "Service temporarily unavailable.");
      }
      if (path === "/api/v1/audit-events") return failed(429, "Too many requests.");
      return ok(EMPTY_PAGE);
    });

    render(await DashboardPage());

    expect(screen.getByText("Couldn't load active encounters")).toBeTruthy();
    expect(screen.getByText(/Service temporarily unavailable\./)).toBeTruthy();
    expect(screen.queryByText("No encounters in progress")).toBeNull();
    expect(screen.getByText("Couldn't load recent audit events")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Try again" }).length).toBe(2);
    // Panels that did load still show their honest empty state.
    expect(screen.getByText("No scheduled encounters")).toBeTruthy();
    expect(screen.getByText("No appointments")).toBeTruthy();
  });

  it("an empty but successful load still shows the empty state", async () => {
    apiGet.mockImplementation(async () => ok(EMPTY_PAGE));

    render(await DashboardPage());

    expect(screen.getByText("No encounters in progress")).toBeTruthy();
    expect(screen.queryByText(/Couldn't load/)).toBeNull();
  });
});

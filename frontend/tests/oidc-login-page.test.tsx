/**
 * AUD-038: the sign-in page offers single sign-on only when the BFF has an
 * OIDC client configured (a server-side check), and reports a failed attempt
 * with one generic message.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

vi.mock("server-only", () => ({}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }) }));

import LoginPage from "@/app/login/page";
import { SSO_FAILED_MESSAGE } from "@/app/login/messages";

afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

function configure(): void {
  vi.stubEnv("OIDC_ISSUER", "https://idp.test.example/pool");
  vi.stubEnv("OIDC_CLIENT_ID", "mediflow-bff");
  vi.stubEnv("OIDC_REDIRECT_URI", "http://127.0.0.1:3000/api/auth/oidc/callback");
  vi.stubEnv("OIDC_STATE_SECRET", "synthetic-state-secret-for-tests-0123456789");
}

async function show(params: Record<string, string> = {}): Promise<void> {
  render(await LoginPage({ searchParams: Promise.resolve(params) }));
}

function ssoLink(): HTMLAnchorElement | null {
  return screen.queryByRole("link", { name: "Sign in with single sign-on" });
}

describe("single sign-on on the sign-in page", () => {
  it("is hidden while the BFF has no OIDC client", async () => {
    vi.stubEnv("OIDC_ISSUER", "");
    await show();

    expect(ssoLink()).toBeNull();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeTruthy();
  });

  it("is a plain link to the start route when configured", async () => {
    configure();
    await show();

    expect(ssoLink()?.getAttribute("href")).toBe("/api/auth/oidc/start");
    expect(ssoLink()?.closest("form")).toBeNull();
  });

  it("carries a validated return path", async () => {
    configure();
    await show({ from: "/dashboard/encounters" });
    expect(ssoLink()?.getAttribute("href")).toBe("/api/auth/oidc/start?from=%2Fdashboard%2Fencounters");
    cleanup();

    await show({ from: "//evil.example" });
    expect(ssoLink()?.getAttribute("href")).toBe("/api/auth/oidc/start?from=%2Fdashboard");
  });

  it("reports a failed attempt with one generic message", async () => {
    configure();
    await show({ error: "sso" });
    expect(screen.getByRole("alert").textContent).toBe(SSO_FAILED_MESSAGE);
    cleanup();

    await show({ error: "<script>alert(1)</script>" });
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

import { expect, signIn, test } from "./fixtures";

test.describe("browser security controls (AUD-017)", () => {
  test("the login page is served with a nonce-based Content-Security-Policy", async ({ page }) => {
    const response = await page.goto("/login");
    expect(response?.status()).toBe(200);
    const headers = response?.headers() ?? {};
    const policy = headers["content-security-policy"] ?? "";
    expect(policy).toContain("default-src 'self'");
    expect(policy).toMatch(/script-src 'self' 'nonce-[A-Za-z0-9+/=]{16,}' 'strict-dynamic'/);
    expect(policy).toContain("object-src 'none'");
    expect(policy).toContain("frame-ancestors 'none'");
    expect(headers["x-content-type-options"]).toBe("nosniff");
    // The page still renders and is interactive under that policy (the
    // automatic fixture fails the test on any reported violation).
    await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  test("each page gets a fresh nonce", async ({ request }) => {
    const nonce = async () =>
      /'nonce-([^']+)'/.exec((await request.get("/login")).headers()["content-security-policy"] ?? "")?.[1];
    const [first, second] = [await nonce(), await nonce()];
    expect(first).toBeTruthy();
    expect(second).not.toBe(first);
  });

  test("a cross-site POST to the patient API is refused before it reaches the backend", async ({
    page,
    playwright,
    baseURL,
  }) => {
    // Even with a valid session cookie, a request from another origin is refused.
    await signIn(page, "admin");
    const cookies = await page.context().cookies();
    const attacker = await playwright.request.newContext({
      baseURL,
      extraHTTPHeaders: {
        Origin: "https://attacker.example",
        Cookie: cookies.map((cookie) => `${cookie.name}=${cookie.value}`).join("; "),
      },
    });
    const crossSite = await attacker.post("/api/patients", {
      data: { first_name: "Mallory", last_name: "Forged", date_of_birth: "1990-01-01" },
    });
    expect(crossSite.status()).toBe(403);
    expect(await crossSite.json()).toMatchObject({
      error_code: "cross_site_request_rejected",
      reason: "origin_mismatch",
    });
    await attacker.dispose();
  });

  test("a POST without any Origin or Referer is refused too", async ({ playwright, baseURL }) => {
    const anonymous = await playwright.request.newContext({ baseURL });
    const response = await anonymous.post("/api/patients", { data: {} });
    expect(response.status()).toBe(403);
    expect(await response.json()).toMatchObject({ reason: "origin_missing" });
    await anonymous.dispose();
  });
});

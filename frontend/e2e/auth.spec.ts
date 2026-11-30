import { expect, signIn, signOut, test } from "./fixtures";

test.describe("sign-in and sign-out", () => {
  test("a signed-out visitor is sent to sign-in from a protected page", async ({ page }) => {
    await page.goto("/dashboard/encounters");
    await expect(page).toHaveURL(/\/login\?from=%2Fdashboard%2Fencounters$/);
    await expect(page.getByRole("heading", { name: "Good care starts here." })).toBeVisible();
  });

  test("an unknown account is refused with a message", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill("nobody@example.com");
    await page.getByLabel("Password", { exact: true }).fill("Not-the-password-123");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
    await expect(page).toHaveURL(/\/login$/);
  });

  test("an administrator signs in, sees the workspace and signs out", async ({ page }) => {
    await signIn(page, "admin");
    await expect(page.getByRole("link", { name: "Patients" }).first()).toBeVisible();
    await signOut(page);
    // The session cookie is gone: the workspace is closed again.
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login\?from=%2Fdashboard$/);
  });

  test("a doctor signs in without the administrator-only navigation", async ({ page }) => {
    await signIn(page, "doctor");
    await expect(page.getByRole("link", { name: "Encounters" }).first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Audit trail" })).toHaveCount(0);
    await signOut(page);
  });
});

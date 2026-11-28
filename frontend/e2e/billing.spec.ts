/**
 * Billing: an administrator raises a draft invoice for a patient, issues it and
 * records payments until it is settled. Totals are computed by the backend.
 */

import { createPatient, expect, signIn, status, test } from "./fixtures";

test("an administrator creates and issues an invoice, then records payments", async ({ page }) => {
  await signIn(page, "admin");
  const patient = await createPatient(page, "Billing");

  await page.goto(`/dashboard/patients/${patient.id}/billing/new`);
  await page.getByLabel("Description").fill("General consultation");
  await page.getByLabel("Quantity").fill("2");
  await page.getByLabel("Unit price").fill("45.50");
  await page.getByRole("button", { name: "Create draft invoice" }).click();
  await expect(page).toHaveURL(/\/billing\/[0-9a-f-]{36}$/);

  const summary = page.locator("dl").first();
  await expect(status(page, "Draft")).toBeVisible();
  await expect(summary).toContainText("91.00");
  await expect(page.getByRole("heading", { name: "Record a payment" })).toHaveCount(0);

  await page.getByRole("button", { name: "Issue invoice" }).click();
  await expect(status(page, "Issued")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Record a payment" })).toBeVisible();

  // A part payment leaves a balance; the rest settles the invoice.
  await page.getByLabel(/^Amount/).fill("50.00");
  await page.getByLabel("Method").selectOption("card");
  await page.getByLabel("Reference").fill("POS-0001");
  await page.getByRole("button", { name: "Record payment" }).click();
  await expect(status(page, "Partially paid")).toBeVisible();
  await expect(summary).toContainText("41.00");

  await page.getByLabel(/^Amount/).fill("41.00");
  await page.getByRole("button", { name: "Record payment" }).click();
  await expect(status(page, "Paid")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Record a payment" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Payments" })).toBeVisible();
  await expect(page.getByText("POS-0001")).toBeVisible();
});

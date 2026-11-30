/**
 * Shared helpers for the E2E journeys. Credentials and names come from the
 * throwaway stack started by `npm run e2e` (scripts/e2e_stack.py): the users
 * exist only in that run's new database and their passwords only in memory.
 */

import { expect, test as base, type Locator, type Page } from "@playwright/test";

export type Role = "admin" | "doctor";

export interface TestUser {
  email: string;
  password: string;
  name: string;
}

function required(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`${name} is not set. Run the suite with \`npm run e2e\`.`);
  return value;
}

export function user(role: Role): TestUser {
  const prefix = `E2E_${role.toUpperCase()}`;
  return {
    email: required(`${prefix}_EMAIL`),
    password: required(`${prefix}_PASSWORD`),
    name: required(`${prefix}_NAME`),
  };
}

/** Unique per run and per call, so journeys never collide on shared data. */
export function uniqueName(prefix: string): string {
  const run = (process.env.E2E_RUN_ID ?? "local").slice(0, 6);
  return `${prefix} ${run}${Math.random().toString(36).slice(2, 7)}`;
}

/**
 * Every test fails if the browser reports a Content-Security-Policy violation
 * on any page it visited (AUD-017): the app must work under its own policy.
 */
export const test = base.extend<{ cspViolations: string[] }>({
  cspViolations: [
    async ({ page }, use) => {
      const violations: string[] = [];
      await page.addInitScript(() => {
        document.addEventListener("securitypolicyviolation", (event) => {
          console.error(
            `[csp-violation] ${event.violatedDirective} blocked ${event.blockedURI || "inline"}`
          );
        });
      });
      page.on("console", (message) => {
        const text = message.text();
        if (text.includes("[csp-violation]") || /Content Security Policy/i.test(text)) {
          violations.push(`${page.url()}: ${text}`);
        }
      });
      await use(violations);
      expect(violations, "Content-Security-Policy violations").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

export async function signIn(page: Page, role: Role): Promise<TestUser> {
  const account = user(role);
  await page.goto("/login");
  await page.getByLabel("Email").fill(account.email);
  await page.getByLabel("Password", { exact: true }).fill(account.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.locator(".topbar-user-name")).toHaveText(account.name);
  return account;
}

export async function signOut(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
}

/** Chooses an option in a SearchPicker combobox by typing part of its label (AUD-033). */
export async function pick(page: Page, label: string, search: string): Promise<void> {
  const combobox = page.getByRole("combobox", { name: label });
  await combobox.click();
  await combobox.fill(search);
  const option = page.getByRole("option", { name: new RegExp(escapeRegExp(search)) });
  await expect(option).toHaveCount(1);
  await option.click();
  await expect(combobox).toHaveValue(new RegExp(escapeRegExp(search)));
}

/** The record's status badge (`StatusBadge`) showing exactly this label. */
export function status(page: Page, label: string): Locator {
  return page.locator("main span.status").filter({ hasText: new RegExp(`^${escapeRegExp(label)}$`) });
}

export function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export interface CreatedPatient {
  id: string;
  firstName: string;
  lastName: string;
  fullName: string;
}

/** Adds a patient through the real form, as an administrator (already signed in). */
export async function createPatient(page: Page, lastNamePrefix = "Tester"): Promise<CreatedPatient> {
  const firstName = "Asha";
  const lastName = uniqueName(lastNamePrefix).replace(/\s+/g, "-");
  await page.goto("/dashboard/patients/new");
  await page.getByLabel("First name").fill(firstName);
  await page.getByLabel("Last name").fill(lastName);
  await page.getByLabel("Date of birth").fill("1984-03-14");
  await page.getByLabel("Phone number").fill("+15550100123");
  await page.getByRole("button", { name: "Add patient" }).click();
  await expect(page).toHaveURL(/\/dashboard\/patients\/[0-9a-f-]{36}$/);
  const id = page.url().split("/").pop() ?? "";
  return { id, firstName, lastName, fullName: `${firstName} ${lastName}` };
}

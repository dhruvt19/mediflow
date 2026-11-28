/**
 * Automated accessibility scan of the core pages (AUD-043).
 *
 * axe-core runs the WCAG 2.0/2.1 A and AA rules in the real browser. The
 * acceptance bar is zero *serious* or *critical* violations on each page;
 * moderate and minor findings are reported in the test output but do not fail.
 * axe is evaluated through the DevTools protocol, so the page's own
 * Content-Security-Policy stays in force (the CSP fixture still checks it).
 */

import { readFileSync } from "node:fs";

import type { Page } from "@playwright/test";
import type { AxeResults, Result } from "axe-core";

import { createPatient, expect, signIn, test } from "./fixtures";

const AXE_SOURCE = readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const WCAG_AA = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const BLOCKING = new Set(["serious", "critical"]);

async function audit(page: Page, label: string): Promise<Result[]> {
  await page.waitForLoadState("networkidle");
  await page.evaluate(AXE_SOURCE);
  const results = await page.evaluate(
    (tags) =>
      (window as unknown as { axe: { run: (ctx: Document, opts: object) => Promise<AxeResults> } }).axe.run(
        document,
        { runOnly: { type: "tag", values: tags }, resultTypes: ["violations"] },
      ),
    WCAG_AA,
  );
  for (const violation of results.violations) {
    console.log(
      `[axe] ${label}: ${violation.impact ?? "unknown"} ${violation.id} (${violation.nodes.length} nodes) ${violation.helpUrl}`,
    );
  }
  return results.violations.filter((item) => BLOCKING.has(item.impact ?? ""));
}

function describe(violations: Result[]): string[] {
  return violations.map(
    (item) =>
      `${item.impact} ${item.id}: ${item.help} -> ${item.nodes
        .slice(0, 3)
        .map((node) => node.target.join(" "))
        .join(" | ")}`,
  );
}

test("the sign-in page has no serious accessibility violations", async ({ page }) => {
  await page.goto("/login");
  expect(describe(await audit(page, "/login"))).toEqual([]);
});

test.describe.serial("signed-in pages", () => {
  test("the administrator's core pages have no serious accessibility violations", async ({
    page,
  }) => {
    await signIn(page, "admin");
    const patient = await createPatient(page, "Axe");
    const pages = [
      "/dashboard",
      "/dashboard/patients",
      `/dashboard/patients/${patient.id}`,
      "/dashboard/patients/new",
      "/dashboard/encounters",
      "/dashboard/encounters/new",
      "/dashboard/appointments",
      "/dashboard/appointments/new",
      `/dashboard/patients/${patient.id}/billing/new`,
      "/dashboard/knowledge",
      "/dashboard/audit",
    ];
    const failures: string[] = [];
    for (const path of pages) {
      await page.goto(path);
      failures.push(...describe(await audit(page, path)).map((line) => `${path}: ${line}`));
    }
    expect(failures).toEqual([]);
  });

  test("the doctor's encounter list has no serious accessibility violations", async ({ page }) => {
    await signIn(page, "doctor");
    await page.goto("/dashboard/encounters");
    expect(describe(await audit(page, "/dashboard/encounters (doctor)"))).toEqual([]);
  });
});

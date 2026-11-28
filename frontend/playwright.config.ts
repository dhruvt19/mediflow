/**
 * Browser E2E suite for the core journeys (AUD-031).
 *
 * Run it with `npm run e2e`, which starts a throwaway stack first (a new
 * PostgreSQL container, the API, the frontend and generated test users; see
 * scripts/e2e_stack.py and docs/testing-e2e.md) and passes its address and the
 * generated credentials in E2E_* variables. There is deliberately no
 * `webServer` here: the suite never runs against a developer or demo stack.
 *
 * Traces are off by default because they record typed text, including the
 * generated passwords; set E2E_TRACE=1 to keep a trace of a failing test.
 */

import { defineConfig, devices } from "@playwright/test";

const baseURL = process.env.E2E_BASE_URL;
if (!baseURL) {
  throw new Error("E2E_BASE_URL is not set. Run the suite with `npm run e2e`.");
}
const results = process.env.E2E_RESULTS_DIR ?? "test-results/e2e-stack";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.spec.ts",
  outputDir: "test-results/e2e",
  // One shared stack and one database: keep journeys sequential and isolated by data.
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  // `next dev` compiles each route on first use, which can take a while on Windows.
  timeout: 180_000,
  expect: { timeout: 30_000 },
  reporter: [["list"], ["junit", { outputFile: `${results}/e2e.xml` }]],
  use: {
    baseURL,
    navigationTimeout: 120_000,
    actionTimeout: 30_000,
    trace: process.env.E2E_TRACE === "1" ? "retain-on-failure" : "off",
    screenshot: "only-on-failure",
    video: "off",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});

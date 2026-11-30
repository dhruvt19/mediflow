import { configDefaults, defineConfig } from "vitest/config";
import path from "node:path";

/**
 * Minimal test setup for the Pre-Visit Copilot (Phase 11B-8).
 *
 * This is the repository's first frontend test runner: the project previously
 * had only `type-check`/`lint`/`build`, so the requirement to add frontend
 * tests needed one new dev-only dependency set. It configures the same `@/`
 * path alias the app already uses and nothing else.
 *
 * JSX is transformed by esbuild's automatic runtime rather than the React
 * plugin: the plugin adds a transform step that makes worker startup exceed
 * the pool timeout on this platform, and the components under test need no
 * React-specific transform.
 */
// The AUD-032 tests assert India wall-clock values (UTC+5:30). Assigning
// process.env.TZ inside a test does not change the zone of a worker thread
// (CI runs `--pool=threads`), so fix it here, before any worker starts, and
// the suite gives the same result on a UTC runner as on an IST laptop.
process.env.TZ = "Asia/Kolkata";

export default defineConfig({
  resolve: {
    alias: { "@": path.resolve(__dirname, ".") },
  },
  test: {
    environment: "jsdom",
    include: ["tests/**/*.test.ts", "tests/**/*.test.tsx"],
    // This real PostgreSQL transport case runs in the guarded Python harness.
    // Its dedicated CI gate must pass; it is not an optional skipped unit test.
    exclude: [...configDefaults.exclude, "tests/transport-postgres.integration.test.ts"],
    passWithNoTests: false,
  },
});

/**
 * `npm run e2e [-- --frontend production] [-- <playwright arguments>]`
 *
 * Starts the throwaway stack in scripts/e2e_stack.py (new PostgreSQL container,
 * API, frontend, generated test users), runs Playwright against it and removes
 * everything afterwards. See docs/testing-e2e.md.
 */

import { spawnSync } from "node:child_process";
import path from "node:path";

import { REPOSITORY, backendPython } from "../scripts/backend-python.mjs";

const result = spawnSync(
  backendPython(),
  [path.join(REPOSITORY, "scripts", "e2e_stack.py"), ...process.argv.slice(2)],
  { stdio: "inherit" }
);
if (result.error) {
  console.error(`Could not start the E2E stack: ${result.error.message}`);
  process.exit(1);
}
process.exit(result.status ?? 1);

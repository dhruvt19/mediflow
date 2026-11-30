/**
 * Backend API contract: generation and drift check (AUD-031).
 *
 *   npm run contract:generate  rewrite lib/api-schema.json and lib/api-schema.d.ts
 *   npm run contract:check     regenerate both into a temporary directory, fail if
 *                              either differs from the committed copy, then
 *                              type-check lib/contract-checks.ts against them
 *
 * The OpenAPI document comes from `scripts/export_openapi.py`, which builds the
 * FastAPI app without starting it (no database, network or provider access).
 * Python is `MEDIFLOW_PYTHON` when set, else the backend virtualenv, else the
 * `python` on PATH (CI installs the backend before running this).
 *
 * `contract:check --report-dir DIR` also writes the regenerated files to DIR so
 * a failing CI run can publish exactly what changed.
 */

import { spawnSync } from "node:child_process";
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import openapiTS, { astToString } from "openapi-typescript";

import { REPOSITORY, backendPython } from "./backend-python.mjs";

const FRONTEND = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const EXPORTER = path.join(REPOSITORY, "scripts", "export_openapi.py");
const COMMITTED = {
  schema: path.join(FRONTEND, "lib", "api-schema.json"),
  types: path.join(FRONTEND, "lib", "api-schema.d.ts"),
};

const BANNER = `/**
 * GENERATED FILE - do not edit. Regenerate with \`npm run contract:generate\`.
 *
 * TypeScript view of the backend OpenAPI document in ./api-schema.json,
 * produced by openapi-typescript. lib/contract-checks.ts compares the
 * hand-written UI types in lib/types.ts against it (AUD-031).
 */

`;

function run(command, args, label) {
  const result = spawnSync(command, args, { cwd: FRONTEND, stdio: "inherit" });
  if (result.error) throw new Error(`${label} could not start: ${result.error.message}`);
  if (result.status !== 0) throw new Error(`${label} failed with exit code ${result.status}`);
}

async function generate(directory) {
  mkdirSync(directory, { recursive: true });
  const schemaPath = path.join(directory, "api-schema.json");
  const typesPath = path.join(directory, "api-schema.d.ts");
  run(backendPython(), [EXPORTER, "--output", schemaPath], "OpenAPI export");
  const schema = JSON.parse(readFileSync(schemaPath, "utf8"));
  // A schema default makes a field optional to send. Responses always carry it;
  // lib/contract-checks.ts reads them through `Wire` for that reason.
  const ast = await openapiTS(schema, { silent: true, defaultNonNullable: false });
  writeFileSync(typesPath, BANNER + astToString(ast), "utf8");
  return { schema: schemaPath, types: typesPath };
}

/** Line endings are a checkout setting, not part of the contract. */
function normalized(file) {
  return existsSync(file) ? readFileSync(file, "utf8").replace(/\r\n/g, "\n") : null;
}

function describeSchemaDrift(committedFile, regeneratedFile) {
  const before = JSON.parse(normalized(committedFile) ?? "{}");
  const after = JSON.parse(normalized(regeneratedFile));
  const lines = [];
  for (const [section, pick] of [
    ["path", (document) => document.paths ?? {}],
    ["schema", (document) => document.components?.schemas ?? {}],
  ]) {
    const old = pick(before);
    const current = pick(after);
    for (const name of new Set([...Object.keys(old), ...Object.keys(current)])) {
      if (!(name in old)) lines.push(`  + ${section} ${name}`);
      else if (!(name in current)) lines.push(`  - ${section} ${name}`);
      else if (JSON.stringify(old[name]) !== JSON.stringify(current[name])) {
        lines.push(`  ~ ${section} ${name}`);
      }
    }
  }
  return lines.length ? lines : ["  (document metadata changed)"];
}

function reportDirectory(args) {
  const index = args.indexOf("--report-dir");
  return index >= 0 ? path.resolve(args[index + 1] ?? "") : null;
}

async function check(args) {
  const scratch = mkdtempSync(path.join(tmpdir(), "mediflow-contract-"));
  try {
    const regenerated = await generate(scratch);
    const report = reportDirectory(args);
    if (report) {
      mkdirSync(report, { recursive: true });
      copyFileSync(regenerated.schema, path.join(report, "api-schema.json"));
      copyFileSync(regenerated.types, path.join(report, "api-schema.d.ts"));
    }
    const drifted = Object.keys(COMMITTED).filter(
      (key) => normalized(COMMITTED[key]) !== normalized(regenerated[key])
    );
    if (drifted.length) {
      console.error("API contract drift: the committed contract no longer matches the backend.");
      for (const key of drifted) {
        console.error(`- ${path.relative(FRONTEND, COMMITTED[key])} is out of date`);
      }
      if (drifted.includes("schema")) {
        console.error(describeSchemaDrift(COMMITTED.schema, regenerated.schema).join("\n"));
      }
      console.error(
        "Run `npm run contract:generate`, review the diff, and update lib/types.ts and " +
          "lib/contract-checks.ts if the UI reads a changed shape."
      );
      process.exitCode = 1;
      return;
    }
    console.log("API contract matches the backend; type-checking the UI types against it.");
    const tsc = path.join(FRONTEND, "node_modules", "typescript", "bin", "tsc");
    run(process.execPath, [tsc, "-p", "tsconfig.contract.json"], "Contract type-check");
    console.log("Contract checks passed.");
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
}

async function main() {
  const [command, ...args] = process.argv.slice(2);
  if (command === "generate") {
    const scratch = mkdtempSync(path.join(tmpdir(), "mediflow-contract-"));
    try {
      const generated = await generate(scratch);
      copyFileSync(generated.schema, COMMITTED.schema);
      copyFileSync(generated.types, COMMITTED.types);
      const updated = [COMMITTED.schema, COMMITTED.types].map((file) => path.relative(FRONTEND, file));
      console.log(`Updated ${updated.join(" and ")}.`);
    } finally {
      rmSync(scratch, { recursive: true, force: true });
    }
  } else if (command === "check") {
    await check(args);
  } else {
    console.error("Usage: node scripts/contract.mjs generate | check [--report-dir DIR]");
    process.exitCode = 2;
  }
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
});

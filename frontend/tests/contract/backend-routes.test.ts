// @vitest-environment node
/**
 * AUD-031: every backend path the frontend calls exists in the backend's
 * OpenAPI document (lib/api-schema.json, kept current by `npm run
 * contract:check`), with the HTTP method and query parameters the call uses.
 *
 * The frontend reaches the backend only through a handful of helpers
 * (`apiGet`, `proxyQuery`, `proxyMutation`, `proxyUpload`, `proxyBinaryGet`,
 * `backendFetch`), always with a literal `/api/v1/...` path, so a source scan
 * finds every call. A renamed or removed endpoint fails here instead of
 * surfacing as a 404 or 405 in front of a user.
 */

import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import schema from "@/lib/api-schema.json";

const FRONTEND = path.resolve(__dirname, "..", "..");
const SCANNED_DIRECTORIES = ["app", "components", "lib"];
const GENERATED = new Set([path.join("lib", "api-schema.d.ts"), path.join("lib", "contract-checks.ts")]);

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

interface BackendCall {
  file: string;
  line: number;
  path: string;
  method: Method | null;
  queryKeys: string[];
}

interface Operation {
  parameters?: { in: string; name: string }[];
}

const PATHS = schema.paths as unknown as Record<string, Record<string, Operation>>;

/** `/api/v1/patients/{patient_id}` and `/api/v1/patients/${id}` both become `/api/v1/patients/{}`. */
function template(value: string): string {
  return value.replace(/\$\{[^}]*\}|\{[^}]*\}/g, "{}").replace(/\/+$/, "");
}

const OPERATIONS = new Map(Object.entries(PATHS).map(([route, item]) => [template(route), item]));

function sourceFiles(directory: string): string[] {
  return readdirSync(path.join(FRONTEND, directory), { withFileTypes: true }).flatMap((entry) => {
    const relative = path.join(directory, entry.name);
    if (entry.isDirectory()) return sourceFiles(relative);
    return /\.(ts|tsx)$/.test(entry.name) && !GENERATED.has(relative) ? [relative] : [];
  });
}

/** Comments may quote paths loosely; only code is the contract. */
function withoutComments(source: string): string {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, (comment) => comment.replace(/[^\n]/g, " "))
    .replace(/(^|[^:"'`\\])\/\/[^\n]*/g, (_match, prefix: string) => prefix);
}

const GET_HELPERS = new Set(["apiGet", "proxyQuery", "proxyProtectedGet", "proxyBinaryGet"]);

function methodOf(helper: string | undefined, after: string): Method | null {
  if (!helper) return null;
  if (GET_HELPERS.has(helper)) return "GET";
  if (helper === "proxyUpload") return "POST";
  if (helper === "proxyMutation") {
    const method = /^\s*,\s*"([A-Z]+)"/.exec(after)?.[1];
    return (method as Method | undefined) ?? null;
  }
  if (helper === "backendFetch") {
    const options = /^\s*,\s*\{([\s\S]*?)\}/.exec(after)?.[1] ?? "";
    return ((/method:\s*"([A-Z]+)"/.exec(options)?.[1] as Method | undefined) ?? "GET");
  }
  return null;
}

/** Keys of an inline `{ limit: 20, role: "doctor" }` query object passed to `apiGet`. */
function queryKeysOf(helper: string | undefined, after: string): string[] {
  if (helper !== "apiGet") return [];
  const literal = /^\s*,\s*\{([^{}]*)\}/.exec(after)?.[1];
  if (!literal) return [];
  return [...literal.matchAll(/(?:^|,)\s*(\w+)\s*(?=[:,]|$)/g)].map((match) => match[1]);
}

function backendCalls(): BackendCall[] {
  const calls: BackendCall[] = [];
  for (const file of SCANNED_DIRECTORIES.flatMap(sourceFiles)) {
    const source = withoutComments(readFileSync(path.join(FRONTEND, file), "utf8"));
    for (const match of source.matchAll(/(["'`])(\/api\/v1\/[^"'`?]*)(\?[^"'`]*)?\1/g)) {
      const start = match.index ?? 0;
      const before = source.slice(Math.max(0, start - 160), start);
      const after = source.slice(start + match[0].length, start + match[0].length + 400);
      const helper = /(\w+)\s*(?:<[^;]*>)?\(\s*(?:\w+\s*,\s*)?$/.exec(before)?.[1];
      calls.push({
        file: file.split(path.sep).join("/"),
        line: source.slice(0, start).split("\n").length,
        path: match[2],
        method: methodOf(helper, after),
        queryKeys: queryKeysOf(helper, after),
      });
    }
  }
  return calls;
}

const CALLS = backendCalls();

describe("frontend calls to the backend match its OpenAPI contract", () => {
  it("finds the frontend's backend calls", () => {
    // Guards the scan itself: a broken pattern must not pass vacuously.
    expect(CALLS.length).toBeGreaterThan(100);
    expect(CALLS.filter((call) => call.method !== null).length).toBeGreaterThan(100);
  });

  it("only calls backend paths that exist", () => {
    const unknown = CALLS.filter((call) => !OPERATIONS.has(template(call.path))).map(
      (call) => `${call.file}:${call.line} ${call.path}`
    );
    expect(unknown).toEqual([]);
  });

  it("uses a method each path supports", () => {
    const unsupported = CALLS.filter((call) => {
      const item = OPERATIONS.get(template(call.path));
      return item && call.method && !(call.method.toLowerCase() in item);
    }).map((call) => `${call.file}:${call.line} ${call.method} ${call.path}`);
    expect(unsupported).toEqual([]);
  });

  it("sends only query parameters the endpoint declares", () => {
    const undeclared = CALLS.flatMap((call) => {
      const operation = OPERATIONS.get(template(call.path))?.[call.method?.toLowerCase() ?? ""];
      if (!operation) return [];
      const declared = new Set(
        (operation.parameters ?? []).filter((parameter) => parameter.in === "query").map((p) => p.name)
      );
      return call.queryKeys
        .filter((key) => !declared.has(key))
        .map((key) => `${call.file}:${call.line} ${call.method} ${call.path} ?${key}`);
    });
    expect(undeclared).toEqual([]);
  });
});

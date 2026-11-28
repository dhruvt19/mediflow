/**
 * The Python interpreter that has the backend installed: `MEDIFLOW_PYTHON` when
 * set, else the backend virtualenv, else the `python` on PATH (CI installs the
 * backend into it).
 */

import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const REPOSITORY = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");

export function backendPython() {
  if (process.env.MEDIFLOW_PYTHON) return process.env.MEDIFLOW_PYTHON;
  const candidates = [
    path.join(REPOSITORY, "backend", ".venv", "Scripts", "python.exe"),
    path.join(REPOSITORY, "backend", ".venv", "bin", "python"),
  ];
  const fallback = process.platform === "win32" ? "python" : "python3";
  return candidates.find((candidate) => existsSync(candidate)) ?? fallback;
}

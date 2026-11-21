import { defineConfig } from "vitest/config";
import path from "node:path";

/** Executed only by the receipt-bound PostgreSQL acceptance harness. */
export default defineConfig({
  resolve: {
    alias: { "@": path.resolve(__dirname, ".") },
  },
  test: {
    environment: "node",
    include: ["tests/transport-postgres.integration.test.ts"],
    passWithNoTests: false,
  },
});

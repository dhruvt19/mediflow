import { dirname } from "path";
import { fileURLToPath } from "url";

import { STATIC_SECURITY_HEADERS } from "./lib/security/static-headers.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  output: "standalone",
  // Don't advertise the framework (AUD-017).
  poweredByHeader: false,
  // Browser security headers on every response (AUD-017). The per-request
  // Content-Security-Policy is added by proxy.ts, which needs a fresh nonce.
  async headers() {
    return [{ source: "/:path*", headers: [...STATIC_SECURITY_HEADERS] }];
  },
  allowedDevOrigins: ["127.0.0.1"],
  // Pin the Turbopack workspace root to this project so Next.js doesn't
  // try to infer it from an unrelated lockfile higher up the filesystem.
  turbopack: {
    root: __dirname,
  },
  // This repo manages its own AI-agent guidance manually; don't let Next.js
  // auto-generate AGENTS.md/CLAUDE.md files.
  agentRules: false,
};

export default nextConfig;

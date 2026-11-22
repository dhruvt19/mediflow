import { dirname } from "path";
import { fileURLToPath } from "url";

const __dirname = dirname(fileURLToPath(import.meta.url));

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  output: "standalone",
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

import type { NextConfig } from "next";

const config: NextConfig = {
  // The dashboard reads the bot's log files from disk on every request.
  outputFileTracingRoot: __dirname,
  // Don't write AGENTS.md / upgrade notes into the project folder.
  agentRules: false,
  experimental: { agentUpgrade: false },
  // No Next.js "N" badge in the corner while developing (errors still show when there are any).
  devIndicators: false,
};

export default config;

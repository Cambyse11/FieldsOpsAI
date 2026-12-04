import { defineConfig, devices } from "@playwright/test";

import base from "./playwright.config";

/**
 * Captures the README screenshots (docs/screenshots/*.png) from the real application:
 * the same servers as the E2E suite, but with the local embedder and reranker configured
 * in .env (E2E_MODELS=configured) so search results and citations are the real ones.
 * The LLM is still the deterministic fake provider, as the screenshots say.
 *
 *   E2E_USER_PASSWORD=<12+ chars> npx playwright test -c playwright.screenshots.config.ts
 */
const servers = Array.isArray(base.webServer) ? base.webServer : [];

export default defineConfig({
  ...base,
  retries: 0,
  reporter: [["list"]],
  timeout: 120_000,
  use: { ...base.use, trace: "off", screenshot: "off" },
  projects: [
    {
      name: "setup",
      testMatch: /auth\.setup\.ts/,
      use: { ...devices["Desktop Chrome"] },
    },
    {
      name: "screenshots",
      dependencies: ["setup"],
      testMatch: /screenshots\.capture\.ts/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
    },
  ],
  webServer: servers.map((server, index) =>
    index === 0 ? { ...server, env: { ...process.env, E2E_MODELS: "configured" } } : server,
  ),
});

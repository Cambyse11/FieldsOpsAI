import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end suite: a real FastAPI backend on a throwaway `*_e2e` database (fake LLM,
 * hash embeddings: deterministic, nothing downloaded) behind a production Next.js build.
 *
 *   E2E_USER_PASSWORD=<12+ chars> npm run e2e
 *
 * The browser is Playwright's Chromium (`npx playwright install chromium`); set
 * PW_CHANNEL=chrome or PW_CHANNEL=msedge to drive an installed browser instead (managed
 * browsers may forbid this through the RemoteDebuggingAllowed policy).
 */
const password = process.env.E2E_USER_PASSWORD ?? "";
if (password.length < 12) {
  throw new Error("Set E2E_USER_PASSWORD (at least 12 characters) to run the E2E suite.");
}

const API_PORT = 8100;
const WEB_PORT = 3100;
const channel = process.env.PW_CHANNEL ?? "bundled";
const browser = channel === "bundled" ? {} : { channel };

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"], ["html", { open: "never" }]],
  timeout: 60_000,
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "setup",
      testMatch: /auth\.setup\.ts/,
      use: { ...devices["Desktop Chrome"], ...browser },
    },
    {
      name: "e2e",
      dependencies: ["setup"],
      use: { ...devices["Desktop Chrome"], ...browser },
    },
  ],
  webServer: [
    {
      // Recreates, migrates and seeds the e2e database, then serves the API.
      command: `uv run python -m fieldops.devtools.e2e prepare && uv run python -m fieldops.devtools.e2e serve --port ${API_PORT}`,
      cwd: "../backend",
      url: `http://127.0.0.1:${API_PORT}/api/v1/health/ready`,
      timeout: 180_000,
      reuseExistingServer: false,
      stdout: "pipe",
    },
    {
      command: `npx next build && npx next start -H 127.0.0.1 -p ${WEB_PORT}`,
      env: { BACKEND_URL: `http://127.0.0.1:${API_PORT}` },
      url: `http://127.0.0.1:${WEB_PORT}/login`,
      timeout: 300_000,
      reuseExistingServer: false,
    },
  ],
});

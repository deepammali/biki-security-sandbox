/**
 * Browser tests through the real React app and the real API (brief p.7: at
 * least one test must exercise the React-to-API path).
 *
 * Prerequisites: the stack is running (`docker compose up -d`), and
 * `npx playwright install chromium` has been run once. The database is reset
 * to the seeded baseline before the tests (e2e/global-setup.ts).
 */
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  fullyParallel: false,
  workers: 1, // tests share one database
  timeout: 30_000,
  reporter: [["list"], ["json", { outputFile: "../evidence/e2e-results.json" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:5173",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});

import { defineConfig, devices } from "@playwright/test";

// End-to-end tests against a running FinSight (by default the docker compose
// stack on :8080). They click through the real UI, API and database.
//   docker compose up --build --wait && npm run e2e
export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  workers: 1, // the review test changes the database; keep runs ordered
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8080",
    trace: "off",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 1000 } } }],
});

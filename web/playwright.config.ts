import { defineConfig } from "@playwright/test";

// `make e2e` starts the API and the web app if they aren't already running.
export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/demo-data-only.ts",
  timeout: 60_000,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3000",
    viewport: { width: 1440, height: 900 },
    launchOptions: process.env.PW_CHROME_PATH ? { executablePath: process.env.PW_CHROME_PATH } : {},
  },
  webServer: [
    { command: "cd .. && .venv/bin/uvicorn api.main:app --port 8000", url: "http://127.0.0.1:8000/api/health", reuseExistingServer: true, timeout: 120_000 },
    { command: "npm run dev", url: "http://localhost:3000", reuseExistingServer: true, timeout: 120_000 },
  ],
});

import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  timeout: 120000,
  workers: 1,
  expect: { timeout: 18000 },
  use: {
    baseURL: process.env.TEST_ORIGIN || "http://localhost:3100",
    channel: process.env.BROWSER_CHANNEL || "msedge",
    headless: true,
    viewport: { width: 1440, height: 960 },
  },
});

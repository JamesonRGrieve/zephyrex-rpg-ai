// Complete runs of each D&D scenario on a live instance, with every turn's decisions held to their expectations
// (e2e/scenarios.live.spec.ts; the operator, 2026-11-25). LIVE_ORIGIN names the instance.
import { defineConfig, devices } from '@playwright/test';
export default defineConfig({
  testDir: './e2e',
  testMatch: /scenarios\.live\.spec\.ts/,
  timeout: 3 * 60 * 60_000,
  workers: 1,
  reporter: [['list']],
  outputDir: process.env.RC_OUT,
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.LIVE_ORIGIN ?? 'https://rpg.jamesonrgrieve.ca',
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    launchOptions: { executablePath: '/usr/bin/chromium' },
  },
});

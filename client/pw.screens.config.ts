// Every screen of a live instance photographed for UI/UX review (e2e/screens.live.spec.ts; the operator, 2026-11-26).
// LIVE_ORIGIN names the instance, PROD_SESSION the test user's session, RC_OUT where the pictures go.
import { defineConfig, devices } from '@playwright/test';
export default defineConfig({
  testDir: './e2e',
  testMatch: /screens\.live\.spec\.ts/,
  timeout: 20 * 60_000,
  workers: 1,
  reporter: [['list']],
  outputDir: process.env.RC_OUT,
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.LIVE_ORIGIN ?? 'https://rpg.jamesonrgrieve.ca',
    screenshot: 'only-on-failure',
    launchOptions: { executablePath: '/usr/bin/chromium' },
  },
});

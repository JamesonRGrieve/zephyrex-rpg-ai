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
    // A click on a control that never enables (a Send held disabled by a page that stays busy) fails after 10 minutes
    // with a screenshot, instead of waiting out the 3 h test (build88's suite, 2026-11-29: Tavern Start sat silent 90
    // minutes after a finished round, the page idle, no request made).
    actionTimeout: 600_000,
    baseURL: process.env.LIVE_ORIGIN ?? 'https://rpg.jamesonrgrieve.ca',
    screenshot: 'only-on-failure',
    // No screencast in the trace (the operator, 2026-12-01, a faster suite): a failed run of hours spent ~40 minutes
    // saving its frames before the worker was force-killed (suite90). The DOM snapshots and the screenshot stay.
    // No DOM snapshots either (build97's Tavern Start, 2026-12-04: three lanes' pages crashed, "Target crashed", an hour
    // into their sessions, the run's scope at 19.9 GB): the network log and the actions are what a failure is read by.
    trace: { mode: 'retain-on-failure', screenshots: false, snapshots: false },
    launchOptions: { executablePath: '/usr/bin/chromium' },
  },
});

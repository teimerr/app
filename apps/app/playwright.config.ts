import { defineConfig, devices } from '@playwright/test';

import { SPEC_FILE } from './scripts/e2e-coverage.mts';

const port = 8082;
const isCI = Boolean(process.env['CI']);

export default defineConfig({
  testDir: './e2e',
  testMatch: SPEC_FILE,
  fullyParallel: true,
  forbidOnly: isCI,
  // One retry records a trace of the failure; a test that only passes on retry
  // still fails the run, because flaky tests get fixed, not retried.
  retries: isCI ? 1 : 0,
  failOnFlakyTests: isCI,
  reporter: isCI ? [['github'], ['html', { open: 'never' }]] : [['list']],
  use: {
    baseURL: `http://localhost:${port}`,
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
  webServer: {
    command: `pnpm run web:export && pnpm exec expo serve --port ${port}`,
    url: `http://localhost:${port}`,
    reuseExistingServer: !isCI,
    timeout: 300_000,
  },
});

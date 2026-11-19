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
  // The web build served by a real server on a database of its own, with a
  // fake Google (apps/server/tests/e2e_server.py). Needs the Postgres from
  // compose.yaml, or TEST_DATABASE_URL.
  webServer: {
    command: `pnpm run web:export && uv run python ../server/tests/e2e_server.py --port ${port} --web-app dist`,
    url: `http://localhost:${port}/readyz`,
    reuseExistingServer: !isCI,
    timeout: 300_000,
    // SIGTERM rather than Playwright's default SIGKILL, so the server drops its database.
    gracefulShutdown: { signal: 'SIGTERM', timeout: 15_000 },
  },
});

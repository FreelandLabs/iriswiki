import { defineConfig, devices } from '@playwright/test';

// Set PW_CHANNEL=chrome to use an installed Chrome instead of Playwright's own Chromium.
const channel = process.env.PW_CHANNEL || undefined;

export default defineConfig({
  testDir: 'tests',
  timeout: 30_000,
  use: { baseURL: 'http://localhost:4322' },
  webServer: {
    command: 'node scripts/serve.mjs dist-fixtures 4322',
    url: 'http://localhost:4322/',
    reuseExistingServer: true,
  },
  projects: [
    { name: 'ipad', use: { ...devices['iPad (gen 7)'], browserName: 'chromium', channel } },
    { name: 'android-phone', use: { ...devices['Pixel 7'], channel } },
  ],
});

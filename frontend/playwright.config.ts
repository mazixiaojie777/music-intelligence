import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: process.env.MI_E2E_URL ?? 'http://localhost:5173',
    trace: 'retain-on-failure',
    channel: process.env.MI_BROWSER_CHANNEL,
  },
  projects: [{ name:'desktop', use:{...devices['Desktop Chrome']} }],
});

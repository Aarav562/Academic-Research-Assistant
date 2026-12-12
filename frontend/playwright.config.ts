import { defineConfig } from '@playwright/test'

/**
 * Runs against a running app with real models, so it creates accounts and takes a few minutes.
 * Don't point it at a server whose data matters.
 */
export default defineConfig({
  testDir: 'e2e',
  timeout: 15 * 60_000, // local models are slow
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8000',
    channel: 'chrome', // uses the installed browser
    viewport: { width: 1440, height: 900 },
    actionTimeout: 15_000,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
})

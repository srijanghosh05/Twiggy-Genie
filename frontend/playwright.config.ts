import { defineConfig } from '@playwright/test'

/** Browser tests against a RUNNING stack (backend on :8000 with real Gemini, `npm run dev`
on :5173). Not part of `npm test`: they cost a few Gemini calls and the tracking test
waits for a real order to be delivered (4 stages × SIM_SECONDS_PER_STAGE). See e2e/README.md. */
export default defineConfig({
  testDir: './e2e',
  testMatch: '*.e2e.ts',
  outputDir: './e2e/.results',
  workers: 1,
  timeout: 5 * 60_000,
  expect: { timeout: 15_000 },
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173',
    channel: process.env.E2E_CHANNEL ?? 'chrome', // uses the installed Chrome, no browser download
    viewport: { width: 1440, height: 900 },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
})

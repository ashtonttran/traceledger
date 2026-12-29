import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45000,
  expect: { timeout: 15000 },
  outputDir: 'artifacts/phase4-browser-output',
  reporter: [
    ['list'],
    ['json', { outputFile: 'artifacts/phase4-browser-tests.json' }],
    ['junit', { outputFile: 'artifacts/phase4-browser-tests.xml' }],
  ],
  use: {
    acceptDownloads: true,
    // Chromium writes temporary downloads on its Linux filesystem; final artifacts are copied out.
    launchOptions: { downloadsPath: '/tmp/traceledger-downloads' },
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8080',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 1000 } },
    },
  ],
});

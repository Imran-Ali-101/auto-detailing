import { defineConfig } from '@playwright/test';

/*
 * End-to-end checks against the local FastAPI + static server from
 * scripts/dev.py. Both widths from the design brief are projects, so every
 * spec runs at 390px and 1280px.
 */
export default defineConfig({
  testDir: './tests/e2e',
  timeout: 30000,
  fullyParallel: true,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:8000',
    headless: true
  },
  webServer: {
    command: 'python3 scripts/dev.py',
    url: 'http://127.0.0.1:8000/',
    reuseExistingServer: !process.env.CI,
    timeout: 60000
  },
  projects: [
    {
      name: 'mobile-390',
      use: { viewport: { width: 390, height: 844 } }
    },
    {
      name: 'desktop-1280',
      use: { viewport: { width: 1280, height: 800 } }
    }
  ]
});

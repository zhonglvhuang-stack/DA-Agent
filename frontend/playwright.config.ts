import { defineConfig } from '@playwright/test'

const baseURL = 'http://localhost:4173'

export default defineConfig({
  testDir: './tests',
  reporter: 'list',
  use: {
    baseURL,
    channel: process.env.BROWSER_CHANNEL || 'chrome',
    viewport: { width: 1440, height: 960 },
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: 'npm run preview -- --port 4173 --strictPort',
    url: baseURL,
  },
})

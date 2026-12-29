import { defineConfig } from '@playwright/test'

const port = Number(process.env.DA_TEST_PORT ?? 4173)
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('DA_TEST_PORT 应为有效端口号。')
const baseURL = 'http://localhost:' + port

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
    command: 'npm run preview -- --port ' + port + ' --strictPort',
    url: baseURL,
  },
})

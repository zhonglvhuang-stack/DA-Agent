import { chromium } from '@playwright/test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const channel = process.env.BROWSER_CHANNEL || 'chrome'
const pageUrl = new URL('../offline/DA-Agent.html', import.meta.url)
const source = await readFile(pageUrl, 'utf8')
assert.doesNotMatch(source, /X-Admin-Token|VITE_API_BASE_URL|\/api\/(?:model-configs|models|tasks)|192\.168\.\d+\.\d+/i)
const browser = await chromium.launch({ channel })
const errors = []
try {
  const page = await browser.newPage({ offline: true, viewport: { width: 1280, height: 800 } })
  page.setDefaultTimeout(10000)
  page.on('request', request => {
    if (/^https?:/.test(request.url())) errors.push('External request ' + request.url())
  })
  page.on('console', msg => { if (['error', 'warning'].includes(msg.type())) errors.push(msg.text()) })
  page.on('pageerror', error => errors.push(error.message))
  const find = (role, name) => page.getByRole(role, { name, exact: true })
  const button = name => find('button', name).click()
  const link = name => page.getByRole('navigation').getByRole('link', { name, exact: true }).click()
  await page.goto(pageUrl.href)
  assert.equal(await find('button', '后端联调').count(), 0)
  assert.equal(await find('button', '模型配置').count(), 0)
  await page.getByText('电商订单数据集', { exact: false }).first().waitFor()
  assert.equal(await page.locator('.brand img').evaluate(img => img.naturalWidth > 0), true)
  await button('开始治理')
  await button('自动预演')
  await page.getByText('预演完成').waitFor()
  await page.getByRole('link', { name: '查看示例结果' }).click()
  await find('table', '问题清单').waitFor()
  await link('数据画像')
  await button('数据分布')
  await page.locator('.chart svg').waitFor()
  await link('算法实验')
  await page.locator('.chart svg').waitFor()
  await link('实验评测')
  await button('改进结果对比')
  await page.locator('.chart svg').waitFor()
  await link('治理报告')
  const preview = await page.locator('pre').innerText()
  assert.match(preview, /共发现 5 项问题/)
  await button('报告下载')
  const event = page.waitForEvent('download')
  await button('下载示例报告')
  const download = await event
  assert.equal(await readFile(await download.path(), 'utf8'), preview)
  await page.reload()
  await page.locator('pre').waitFor()
  assert.deepEqual(errors, [])
  console.log(channel + ' offline check passed. Six routes, charts, report download and reload. No HTTP requests.')
} catch (error) {
  console.error(errors)
  throw error
} finally {
  await browser.close()
}

import { chromium } from '@playwright/test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { once } from 'node:events'

const channel = process.env.BROWSER_CHANNEL || 'chrome'
const pages = process.argv.includes('--pages')
const file = new URL(pages ? '../pages/index.html' : '../offline/DA-Agent.html', import.meta.url)
const source = await readFile(file, 'utf8')
assert.ok(!/X-Admin-Token|VITE_API_BASE_URL|\/api\/(?:model-configs|models|tasks)|192\.168\.\d+\.\d+/i.test(source),
  'Found a backend reference in the standalone demo.')
const browser = await chromium.launch({ channel })
const errors = []
let server
try {
  let address = file.href
  if (pages) {
    assert.ok(source.includes("connect-src 'none'"))
    server = createServer((request, response) => {
      if (request.method !== 'GET' || request.url !== '/DA-Agent/') {
        response.writeHead(404).end()
        return
      }
      response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' })
      response.end(source)
    })
    server.listen(0, '127.0.0.1')
    await once(server, 'listening')
    address = 'http://127.0.0.1:' + server.address().port + '/DA-Agent/'
  }
  const page = await browser.newPage({ offline: !pages, viewport: { width: 1280, height: 800 } })
  page.setDefaultTimeout(15000)
  const allowedDocument = request => pages && request.url().split('#')[0] === address
    && request.method() === 'GET' && request.resourceType() === 'document'
  if (pages) {
    await page.route('**/*', route => allowedDocument(route.request()) ? route.continue() : route.abort())
  }
  page.on('request', request => {
    if (/^https?:/.test(request.url()) && !allowedDocument(request)) errors.push('Unexpected network request')
  })
  page.on('console', msg => { if (['error', 'warning'].includes(msg.type())) errors.push(msg.text()) })
  page.on('pageerror', error => errors.push(error.message))
  const find = (role, name) => page.getByRole(role, { name, exact: true })
  const button = name => find('button', name).click()
  const link = name => page.getByRole('navigation').getByRole('link', { name, exact: true }).click()
  await page.goto(address)
  await page.getByText(pages ? '公开演示' : '离线演示', { exact: true }).waitFor()
  assert.equal(await find('button', '后端联调').count(), 0)
  assert.equal(await find('button', '模型配置').count(), 0)
  assert.equal(await find('button', '添加 API').count(), 0)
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
  if (pages) {
    for (const name of ['工作台', '数据画像', '智能诊断', '算法实验', '实验评测', '治理报告']) {
      await link(name)
      const heading = find('heading', name === '工作台' ? '数据治理工作台' : name)
      await heading.waitFor()
      assert.ok(page.url().startsWith(address + '#/'))
      await page.reload()
      await heading.waitFor()
    }
    await page.setViewportSize({ width: 360, height: 780 })
    await button('打开导航')
    await link('工作台')
    await find('button', '开始治理').waitFor()
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 360)
  }
  assert.deepEqual(errors, [])
  console.log(channel + (pages ? ' Pages /DA-Agent/' : ' offline') +
    ' check passed. Six routes, charts, report download and reload. No external requests.')
} catch (error) {
  console.error(errors)
  throw error
} finally {
  await browser.close()
  server?.close()
}

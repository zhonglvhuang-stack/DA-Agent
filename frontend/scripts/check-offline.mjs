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
  await button('开始数据治理')
  await page.getByText('预演完成').waitFor()
  await page.getByRole('link', { name: '查看示例结果' }).click()
  await find('table', '问题清单').waitFor()
  await page.getByLabel('筛选问题类型').selectOption('重复标识')
  await page.getByLabel('筛选严重程度').selectOption('中')
  await button('查看证据')
  const drawer = page.getByRole('dialog')
  await drawer.waitFor()
  assert.equal(await drawer.getByRole('table').getByRole('row').count(), 3)
  assert.deepEqual(await drawer.locator('.highlight').allTextContents(), ['OD-1002', 'OD-1002'])
  await page.keyboard.press('Escape')
  await drawer.waitFor({ state: 'hidden' })
  await button('异常数据')
  await page.getByRole('img', { name: /^异常记录散点图/ }).locator('svg').waitFor()
  assert.equal(await find('table','异常数据明细').locator('tbody tr').count(), 2)
  await page.getByRole('button', { name: '查看详情' }).first().click()
  await drawer.getByText(/原始值 1680/).waitFor()
  await page.keyboard.press('Escape')
  await button('执行过程')
  await page.getByText(/未调用在线模型/).waitFor()
  await page.locator('summary').filter({ hasText: '标记异常' }).click()
  await page.getByText(/标记 2 行疑似异常/).waitFor()
  await link('数据画像')
  const chart = name => page.getByRole('img', { name }).locator('svg').waitFor()
  await button('字段统计')
  await chart(/^字段缺失率.*订单金额 11\.1%/)
  await chart(/^问题分布.*缺失值 2 项/)
  await button('数据分布')
  await page.locator('.chart svg').waitFor()
  await link('算法实验')
  await chart(/^补全前后热力图.*第 3 行 补全前 已遮蔽/)
  await page.locator('.chart svg').waitFor()
  await button('异常检测')
  await chart(/^异常检测散点图.*第 6 行.*疑似异常/)
  await link('实验评测')
  await button('改进结果对比')
  await chart(/^均值补全.*MAE 130\.25.*中位数补全.*RMSE 17\.03/)
  await chart(/^3σ 法.*四分位距法.*F1 100/)
  await button('智能体基准评测')
  await page.getByText('合成测试数据', { exact: true }).waitFor()
  assert.equal(await page.locator('input[type=file]').count(), 0)
  await chart(/^版本得分对比 · S-01 0\.66 0\.9/)
  await chart(/^评测结果分布 · 成功 1，部分成功 3，失败 1，跳过 1/)
  await chart(/^维度均分对比 · m1 .* 5 对/)
  await page.getByRole('button', { name: '查看详情' }).first().click()
  await page.getByRole('dialog').getByText(/合成测试数据/).waitFor()
  await button('关闭案例详情')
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
    await find('button', '开始数据治理').waitFor()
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

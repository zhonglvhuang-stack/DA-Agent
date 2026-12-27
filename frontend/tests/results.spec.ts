import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

function button(page: Page, name: string) {
  return page.getByRole('button', { name, exact: true })
}

async function navigate(page: Page, name: string) {
  await page.getByRole('navigation').getByRole('link', { name, exact: true }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(name === '工作台' ? '数据治理工作台' : name)
}

test.beforeEach(async ({ page }) => {
  page.on('pageerror', error => { throw error })
  page.on('console', message => {
    if (['error', 'warning'].includes(message.type())) throw new Error(message.text())
  })
})

test('数据画像保留原始行号，筛选后定位重复记录并复查依据', async ({ page }) => {
  await page.goto('/profile')
  await expect(page.getByRole('definition')).toHaveText(['18 行', '11.1%', '1 项', '2 项'])
  await button(page, '下一页').click()
  await expect(page.getByRole('row').nth(1)).toContainText('OD-1002')
  await page.getByLabel('筛选数据记录').selectOption({ label: '存在问题' })
  await expect(page.getByRole('row')).toHaveCount(6)
  await expect(button(page, '下一页')).toBeDisabled()
  await page.getByRole('row').filter({ hasText: '重复标识' }).getByRole('link').click()
  await expect(page.getByRole('heading', { name: '第 7 行 · 重复标识' })).toBeVisible()
  await expect(page.getByText('与第 2 行的订单编号相同，均为 OD-1002。')).toBeVisible()
  await button(page, '问题清单').click()
  await page.getByLabel('筛选问题类型').selectOption('疑似异常')
  await expect(page.getByRole('row')).toHaveCount(3)
  await button(page, '查看证据').last().click()
  await expect(page.getByRole('heading', { name: '第 15 行 · 疑似异常' })).toBeVisible()
  await expect(page.getByRole('table')).toContainText('788')
})

test('图表与评测按观测值计算，合成参考值只用于核验', async ({ page }) => {
  await page.goto('/experiments')
  await expect(page.locator('.chart svg')).toBeVisible()
  await expect(page.getByRole('img', { name: /^合成参考值/ })).toHaveAccessibleName(/第 3 行 176.*第 12 行 142.*289\.25.*160/)
  await button(page, '异常检测').click()
  await expect(page.getByText(/第 6、15 行超出范围/)).toBeVisible()
  await navigate(page, '实验评测')
  await button(page, '改进结果对比').click()
  const table = page.getByRole('table', { name: '补全误差' })
  await expect(table.getByRole('row').nth(1).getByRole('cell')).toHaveText(['均值补全', '289.25', '130.25', '131.35'])
  await expect(table.getByRole('row').nth(2).getByRole('cell')).toHaveText(['中位数补全', '160', '17', '17.03'])
  await expect(page.getByRole('table', { name: '异常检测评测' }).getByRole('row').last()).toContainText('6、15')
  await navigate(page, '数据画像')
  await button(page, '数据分布').click()
  await expect(page.locator('.chart svg')).toBeVisible()
  await expect(page.getByRole('img', { name: /^记录数/ })).toHaveAccessibleName(/家居 5.*数码 4.*服饰 4.*食品 5/)
})

test('取消后切换案例，自动预演和下载均使用新案例且无外发请求', async ({ page, baseURL }) => {
  const unexpected: string[] = []
  page.on('request', request => {
    const url = new URL(request.url())
    if (url.protocol === 'blob:') return
    if (url.origin !== baseURL || request.method() !== 'GET' || url.search.includes('goal')) unexpected.push(url.href)
  })
  await page.goto('/')
  await button(page, '开始治理').click()
  await button(page, '自动预演').click()
  await button(page, '停止预演').click()
  await page.getByText('电商订单数据集', { exact: false }).first().click()
  await page.getByRole('option', { name: '城市空气质量数据集' }).click()
  await page.getByRole('radio', { name: '异常检测' }).check()
  await page.getByRole('textbox').fill('复核站点 205 <test>')
  await button(page, '开始治理').click()
  await button(page, '自动预演').click()
  await navigate(page, '治理报告')
  await expect(page.getByText('正在自动预演，请稍候…')).toBeVisible()
  const preview = page.locator('pre')
  await expect(preview).toContainText('复核站点 205 <test>', { timeout: 10000 })
  await expect(preview).toContainText('12 行')
  await expect(preview).toContainText('25.0%')
  await expect(preview).not.toContainText('订单')
  const content = await preview.innerText()
  await button(page, '报告下载').click()
  const downloaded = page.waitForEvent('download')
  await button(page, '下载示例报告').click()
  const file = await downloaded
  expect(file.suggestedFilename()).toBe('DA-Agent-air-示例报告.txt')
  expect(await readFile(await file.path(), 'utf8')).toBe(content)
  await navigate(page, '工作台')
  await page.getByRole('link', { name: '查看示例结果' }).click()
  await expect(button(page, '异常检测')).toHaveAttribute('aria-pressed', 'true')
  expect(unexpected).toEqual([])
})

test('无可用案例、数据格式错误和重新加载', async ({ page }) => {
  await page.route('**/samples/cases.json', route => route.fulfill({ json: [] }), { times: 1 })
  await page.goto('/profile')
  await expect(page.getByRole('alert')).toContainText('当前没有可用案例')
  await page.route('**/samples/orders.json', route => route.fulfill({ json: { id: 'air' } }), { times: 1 })
  await button(page, '重新加载').click()
  await expect(page.getByRole('alert')).toContainText('示例数据格式有误')
  await button(page, '重试').click()
  await expect(page.getByRole('table')).toContainText('OD-1001')
})

test('手机宽度下五页所有分栏无整页横向溢出', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 760 })
  for (const route of ['/profile', '/diagnosis', '/experiments', '/evaluation', '/reports']) {
    await page.goto(route)
    await page.locator('.result-body').waitFor()
    for (const tab of await page.getByRole('main').getByRole('group').getByRole('button').all()) {
      await tab.click()
      const name = await tab.innerText()
      if (['数据分布', '缺失值补全', '异常检测', '改进结果对比'].includes(name)) {
        await expect(page.locator('.chart svg')).toBeVisible()
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth), name).toEqual(360)
      expect(await page.locator('.table-wrap').evaluateAll(nodes =>
        nodes.every(table => table.scrollWidth <= table.clientWidth)), name).toBe(true)
    }
  }
})

test('自动预演失败后跨页保留错误，重试后显示新任务的结果', async ({ page }) => {
  await page.route('**/samples/orders.json', route => route.fulfill({ json: { id: 'orders', rows: [] } }), { times: 1 })
  await page.goto('/')
  await button(page, '开始治理').click()
  await button(page, '自动预演').click()
  await expect(page.getByRole('alert')).toContainText('此示例没有数据行', { timeout: 10000 })
  await navigate(page, '数据画像')
  await expect(page.getByRole('alert')).toContainText('此示例没有数据行')
  await expect(page.getByRole('table')).toHaveCount(0)
  await button(page, '重试').click()
  await expect(page.getByRole('table')).toContainText('OD-1001', { timeout: 10000 })
  await expect(page.getByRole('alert')).toHaveCount(0)
  await navigate(page, '工作台')
  await expect(page.getByRole('status')).toHaveText('预演完成')
})

test('零售案例分栏一致，恢复预演配置后不沿用旧任务', async ({ page }) => {
  await page.goto('/')
  await page.getByText('电商订单数据集', { exact: false }).first().click()
  await page.getByRole('option', { name: '零售门店销售数据集' }).click()
  await button(page, '开始治理').click()
  await button(page, '退出预演').click()
  await button(page, '重置').click()
  await navigate(page, '治理报告')
  await expect(page.locator('pre')).toContainText('订单金额')
  await button(page, '预演记录').click()
  await page.getByRole('button', { name: /零售门店销售数据集/ }).click()
  await navigate(page, '数据画像')
  await expect(page.getByRole('definition')).toHaveText(['15 行', '6.7%', '1 项', '1 项'])
  await button(page, '字段统计').click()
  await expect(page.getByRole('table')).toContainText('销售额')
  await navigate(page, '治理报告')
  await expect(page.locator('pre')).toContainText('中位数补全  估计值 1,075')
  await expect(page.locator('pre')).not.toContainText('订单')
})

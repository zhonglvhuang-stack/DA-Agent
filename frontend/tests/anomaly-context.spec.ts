import { expect, test, type Locator, type Page } from '@playwright/test'
import { backend, button, recover } from './backend-fixtures'

// Deliberately put 1, '01' and 0 next to each other, with unrelated scores.
const ids = ['a', 'b', 'c', 'd', 'e', 1, '01', 0, 'f', 'g', 'h', 'i', 'j', 'k', 'l', 'm']
const profile = { file: 'context.csv', rows: ids.length }
const originals = ids.map((row_id, i) => ({
  row_id, file: profile.file, values: { ph: i === 6 ? 0 : i + 2, Temp: 30 + i, Note: i === 10 ? null : 'ok' },
}))
const predictions = ids.map((row_id, i) => ({
  row_id, predicted_label: Number(i === 6), score: i === 6 ? 1.75 : (i * 7 % 13) / 16,
}))
const ph = { column: 'ph', actual_value: 0, anomaly_type: 'iqr' }
const result = {
  status: 'succeeded', verified: true, predictions,
  summary: { total_rows: ids.length, anomaly_count: 1, statistical_review_count: 1,
    missing_rows: 1, missing_cells: 1, missing_only_count: 1, missing_and_anomaly_count: 0,
    missing_and_review_count: 0, unflagged_count: ids.length - 3 },
  anomalies: [{ row_id: '01', ...ph, additional_evidence: [
    { column: 'Temp', actual_value: 36, anomaly_type: 'mad' }, { anomaly_type: 'lof' },
  ] }],
  review_candidates: [{ row_id: 'a', column: 'ph', actual_value: 2, anomaly_type: 'mad' }],
  missing_values: [{ row_id: 'h', column: 'Note' }],
}

function charts(drawer: Locator) {
  const context = drawer.getByRole('region', { name: '记录上下文' })
  const trend = context.getByRole('group', { name: '相邻记录趋势' })
  const distribution = context.getByRole('group', { name: '同字段分布' })
  return { context, trend, distribution, current: trend.locator('[data-current="true"]') }
}

async function loadResult(page: Page, body: object) {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result')
    ? { status: 'succeeded', profile, result, ...body } : { status: 'succeeded' } }))
  await recover(page, 'context')
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await button(page, '异常数据').click()
  const panel = page.getByRole('region', { name: '算法检测结果' })
  const open = () => panel.getByRole('table', { name: '异常数据明细' }).getByText('查看详情').first().click()
  return { api, panel, open, ...charts(panel.getByRole('dialog')) }
}

test('新版按原始顺序定位零值和相邻行，筛选、分数排序和窄屏切换字段不改变样本', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 780 })
  const { api, panel, open, context, trend, distribution, current } = await loadResult(page, { original_rows: originals })
  await panel.getByLabel('搜索异常记录').fill('01')
  await panel.getByLabel('异常分数排序').selectOption('asc')
  await open()
  await expect(trend).toContainText('原始值')
  await expect(distribution).toContainText('原始记录')
  await expect(distribution.locator('[data-current="true"]')).toHaveAttribute('data-value', '0')
  const bins = distribution.locator('[data-count]')
  expect(await bins.evaluateAll(nodes => nodes.reduce((n, el) => n + Number(el.getAttribute('data-count')), 0))).toBe(ids.length)
  await expect(current).toHaveAttribute('data-id', '01')
  await expect(current).toHaveAttribute('data-value', '0')
  const neighbors = trend.locator('[data-id="1"], [data-id="01"], [data-id="0"]')
  expect(await neighbors.evaluateAll(nodes => nodes.map(n => n.getAttribute('data-value')))).toEqual(['7', '0', '9'])
  await panel.getByRole('button', { name: /Temp · MAD/ }).click()
  await expect(context).toContainText('Temp')
  await expect(current).toHaveAttribute('data-value', '36')
  await expect(distribution.locator('[data-current="true"]')).toHaveAttribute('data-value', '36')
  expect(await context.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
  await panel.getByRole('button', { name: /整行 · LOF/ }).click()
  await expect(trend).toContainText('异常分数')
  await expect(current).toHaveAttribute('data-value', '1.75')
  await expect(distribution).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(panel.getByLabel('搜索异常记录')).toHaveValue('01')
  await expect(panel.getByLabel('异常分数排序')).toHaveValue('asc')
  api.verify()
})

test('新版历史恢复同字段分布，缺失和未标记行不沿用已选异常的上下文', async ({ page }) => {
  const { api, panel, open, context } = await loadResult(page, { original_rows: originals })
  for (const scope of ['onlyMissing', 'unflagged']) {
    await panel.getByLabel('记录范围').selectOption(scope)
    await open()
    await expect(panel.getByRole('dialog')).toBeVisible()
    await expect(context).toHaveCount(0)
    await page.keyboard.press('Escape')
  }
  const { trend, distribution, current } = await reopenHistory(page, api.calls)
  await expect(trend).toContainText('原始值')
  await expect(current).toHaveAttribute('data-id', '01')
  await expect(current).toHaveAttribute('data-value', '0')
  await expect(distribution).toContainText('原始记录')
  api.verify()
})

async function reopenHistory(page: Page, calls: string[]) {
  // Disable automatic restoration of the last live task. IndexedDB must
  // supply the complete archived context with no active job or preview.
  await page.evaluate(() => {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith('da-task:')) sessionStorage.removeItem(key)
  })
  const requests = () => calls.filter(call => /\/api\/(tasks|datasets)/.test(call))
  const before = requests()
  await page.reload()
  await button(page, '历史结果').click()
  const history = page.locator('.history-dialog')
  await history.locator('.open').click()
  await history.getByRole('table', { name: '异常数据明细' }).getByText('查看详情').first().click()
  const saved = charts(history.locator('dialog[open]'))
  await expect(saved.context).toBeVisible()
  expect(requests()).toEqual(before)
  return saved
}

test('旧版仅有预测分数和画像时以补充字段定位，历史回看不请求数据或任务', async ({ page }) => {
  const legacy = { status: 'succeeded', source: 'D', verified: true, predictions,
    summary: { total_rows: ids.length, alert_count: 1, review_count: 1 },
    issues: [{ row_id: '01', priority: 'high', column: 'Note', anomaly_type: 'missing', additional_evidence: [ph] }] }
  const { api, open, context, trend, distribution, current } = await loadResult(page, { result: legacy,
    profile: { ...profile, numeric_summary: { ph: { count: ids.length, min: 0, q1: 6, median: 7, q3: 8, max: 14 } } } })
  await open()
  await expect(context).toContainText('ph')
  await expect(trend).toContainText('异常分数')
  await expect(current).toHaveAttribute('data-value', '1.75')
  await expect(distribution).toContainText('画像')
  await expect(distribution.locator('[data-current="true"]')).toHaveAttribute('data-value', '0')
  await expect(distribution.locator('[data-count]')).toHaveCount(0)
  await page.keyboard.press('Escape')
  const saved = await reopenHistory(page, api.calls)
  await expect(saved.current).toHaveAttribute('data-id', '01')
  await expect(saved.trend).toContainText('异常分数')
  await expect(saved.distribution).toContainText('画像')
  api.verify()
})

test('离线样例保留相邻缺失点，连续查看时高亮跟随样例行切换', async ({ page }) => {
  await page.goto('/')
  await button(page, '开始数据治理').click()
  await page.getByText('预演完成').waitFor()
  await page.getByRole('link', { name: '查看异常数据' }).click()
  await page.getByRole('table', { name: '异常数据明细' }).getByText('查看详情').first().click()
  const drawer = page.getByRole('dialog')
  const { trend, distribution, current } = charts(drawer)
  await expect(current).toHaveAttribute('data-id', '6')
  await expect(current).toHaveAttribute('data-value', '1680')
  await expect(trend.locator('[data-id="3"]')).toHaveCount(1)
  await expect(trend.locator('[data-id="3"][data-value]')).toHaveCount(0)
  await expect(distribution.locator('[data-current="true"]')).toHaveAttribute('data-value', '1680')
  const slider = trend.getByRole('slider', { name: '查看相邻记录数值' })
  await slider.press('ArrowRight')
  await expect(slider).toHaveAttribute('aria-valuetext', /218/)
  await expect(current).toHaveAttribute('data-id', '6')
  await trend.getByRole('button', { name: '±10' }).click()
  await expect(trend.locator('[data-id="15"]')).toHaveCount(1)
  await drawer.getByRole('button', { name: '下一条' }).click()
  await expect(current).toHaveAttribute('data-id', '15')
  await expect(current).toHaveAttribute('data-value', '788')
  await expect(distribution.locator('[data-current="true"]')).toHaveAttribute('data-value', '788')
})

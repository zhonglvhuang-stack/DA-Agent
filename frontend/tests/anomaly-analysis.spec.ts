import { expect, test, type Page } from '@playwright/test'
import { backend, button, recover } from './backend-fixtures'
import { backendDiagnosis } from '../src/utils/backendDiagnosis'
import { anomalyData } from '../src/utils/anomalies'
import { analyzeRow } from '../src/utils/anomalyAnalysis'

const profile = { file: 'sample.csv', rows: 12, numeric_summary: {
  ph: { count: 11, q1: 6, q3: 8, median: 7 }, Volume: { count: 12, q1: 2, q3: 10, median: 4 },
} }
const ph = { column: 'ph', anomaly_type: 'iqr', actual_value: 0 }
const regression = { column: 'Open', anomaly_type: 'regression_residual', actual_value: 159.29,
  expected_value: 161.58, difference: -2.29, formula: 'High * 0.99' }
const points = Array.from({ length: 12 }, (_, i) => ({ row_id: i, predicted_label: Number(i === 0), score: 12 - i }))
const split = {
  status: 'succeeded', verified: true, predictions: points,
  summary: { total_rows: 12, anomaly_count: 1, statistical_review_count: 4, unflagged_count: 6,
    missing_rows: 2, missing_cells: 2, missing_only_count: 1, missing_and_anomaly_count: 1, missing_and_review_count: 0 },
  anomalies: [{ row_id: 0, ...ph, additional_evidence: [{ ...ph, anomaly_type: 'mad' }, { anomaly_type: 'lof' }] }],
  review_candidates: [
    { row_id: 1, ...regression, additional_evidence: [{ ...regression, column: 'Low', actual_value: 12,
      expected_value: 0, difference: 12, formula: 'Close * 0.9' }] },
    { row_id: 2, column: 'Date', anomaly_type: 'cadence', actual_value: 5760, expected_value: 4320 },
    { row_id: 3, column: 'Volume', anomaly_type: 'rolling_mad', actual_value: 1254453 },
    { row_id: 4, anomaly_type: 'density' },
  ],
  missing_values: [{ row_id: 0, column: 'Sulfate' }, { row_id: 5, column: 'Volume' }],
}

async function show(page: Page, result: object) {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result')
    ? { status: 'succeeded', profile, result } : { status: 'succeeded' } }))
  await recover(page, 'analysis')
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await button(page, '异常数据').click()
  const panel = page.getByRole('region', { name: '算法检测结果' })
  const rows = panel.getByRole('table', { name: '异常数据明细' }).locator('tbody tr')
  await rows.first().getByText('查看详情').click()
  const drawer = panel.getByRole('dialog')
  await expect(drawer).toBeVisible()
  return { api, panel, rows, drawer }
}

test('新版同一行的范围、零值和缺失独立，复核时可切换公式，间隔使用分钟，缺少窗口不套用全表范围', async ({ page }) => {
  const { api, panel, rows, drawer } = await show(page, split)
  const graph = drawer.getByRole('img')
  await expect(graph).toHaveAccessibleName('原始值 0，参考范围 3 至 11')
  await expect(drawer).toContainText('低于参考下界 3')
  await expect(drawer).toContainText('全表统计参考')
  await expect(drawer).toContainText('缺失字段（1 处）')
  await drawer.getByRole('button', { name: /整行 · LOF/ }).click()
  await expect(graph).toHaveCount(0)
  await expect(drawer).toContainText('局部密度')
  await page.keyboard.press('Escape')
  await panel.getByLabel('记录范围').selectOption('ordinary')
  await rows.first().getByText('查看详情').click()
  await expect(drawer.locator('figure')).toContainText('-1.42%')
  await expect(drawer.locator('code')).toHaveText('High * 0.99')
  await drawer.getByRole('button', { name: /Low/ }).click()
  await expect(drawer.locator('code')).toHaveText('Close * 0.9')
  await expect(drawer.locator('figure')).toContainText('预期值为 0')
  await expect(drawer.locator('figure')).not.toContainText(/%|Infinity|NaN/)
  await page.keyboard.press('ArrowRight')
  await expect(graph).toHaveAccessibleName('实际间隔 4 天，预期间隔 3 天')
  await expect(drawer).toContainText('比预期长 1 天')
  await expect(drawer).not.toContainText('原始值 5760')
  await drawer.getByRole('button', { name: '下一条' }).click()
  await expect(drawer).toContainText('未提供滚动窗口')
  await expect(graph).toHaveCount(0)
  await page.keyboard.press('ArrowRight')
  await expect(drawer).toContainText('密度检测')
  await expect(drawer.getByRole('button', { name: '下一条' })).toBeDisabled()
  await page.keyboard.press('Escape')
  for (const [scope, message] of [['onlyMissing','本行仅有缺失记录'],['unflagged','检测器未标记此行']]) {
    await panel.getByLabel('记录范围').selectOption(scope)
    await rows.first().getByText('查看详情').click()
    await expect(drawer).toContainText(message)
    await expect(graph).toHaveCount(0)
    await page.keyboard.press('Escape')
  }
  api.verify()
})

test('旧版缺失为主、数值为补充，刷新后历史回看沿用保存的画像和建议，无额外任务请求', async ({ page }) => {
  const legacy = { status: 'succeeded', verified: true, source: 'D', predictions: points,
    summary: { total_rows: 12, alert_count: 1, review_count: 1 },
    issues: [{ row_id: 0, column: 'Sulfate', priority: 'high', anomaly_type: 'missing', actual_value: null,
      suggestion: '按原始台账复核', additional_evidence: [ph, ph, { ...ph, row_id: 99, actual_value: 9999 }] }] }
  const { api, drawer } = await show(page, legacy)
  await expect(drawer).toContainText('优先核查 · 原始值 未提供')
  await expect(drawer.getByRole('button', { name: '补充 · ph · IQR' })).toHaveAttribute('aria-pressed', 'true')
  await expect(drawer.locator('aside')).toContainText('按原始台账复核')
  await expect(drawer).not.toContainText('9999')
  await page.keyboard.press('Escape')
  await page.reload()
  await button(page, '历史结果').click()
  const history = page.locator('.history-dialog')
  const before = api.calls.filter(call => call.includes('/api/tasks')).length
  await history.locator('.open').click()
  await history.getByRole('button', { name: '查看详情', exact: true }).first().click()
  const archive = history.locator('dialog[open]')
  await expect(archive.getByRole('img')).toHaveAccessibleName('原始值 0，参考范围 3 至 11')
  await expect(archive).toContainText('后端建议')
  await page.keyboard.press('Escape')
  await expect(history).toBeVisible()
  expect(api.calls.filter(call => call.includes('/api/tasks'))).toHaveLength(before)
  api.verify()
})

test('窄屏按筛选与排序连续跨页，切换后重置分析并返回当前行', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 760 })
  const { api, panel, rows, drawer } = await show(page, split)
  await page.keyboard.press('Escape')
  await panel.getByLabel('记录范围').selectOption('all')
  await panel.getByLabel('异常分数排序').selectOption('asc')
  await panel.getByLabel('搜索异常记录').fill('sample.csv')
  await rows.last().getByText('查看详情').click()
  await expect(drawer).toContainText('10 / 12')
  await expect(drawer.getByRole('img')).toHaveAccessibleName(/实际间隔/)
  await page.keyboard.press('ArrowRight')
  await expect(drawer).toContainText('11 / 12')
  await expect(drawer.locator('code')).toHaveText('High * 0.99')
  await expect(rows).toHaveCount(2)
  await expect(rows.first()).toHaveClass(/active/)
  expect(await drawer.locator('.body').evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
  await page.keyboard.press('ArrowLeft')
  await expect(drawer).toContainText('10 / 12')
  await drawer.getByRole('button', { name: '下一条' }).click()
  await drawer.getByRole('button', { name: '关闭记录详情' }).click()
  await expect(rows.first().getByText('查看详情')).toBeFocused()
  await expect(panel.getByLabel('搜索异常记录')).toHaveValue('sample.csv')
  await expect(panel.getByLabel('异常分数排序')).toHaveValue('asc')
  api.verify()
})

test('从散点打开详情，在两端仍可用方向键返回，查看筛选外的点不重置列表', async ({ page }) => {
  await page.goto('/')
  await button(page, '开始数据治理').click()
  await page.getByText('预演完成').waitFor()
  await page.getByRole('link', { name: '查看异常数据' }).click()
  const dots = page.getByRole('img', { name: /^异常记录散点图/ }).locator('path[fill="#da4059"]')
  await dots.first().click()
  const drawer = page.getByRole('dialog')
  await expect(drawer).toContainText('样例参考范围')
  await expect(dots.first()).toHaveAttribute('stroke-width', /[1-9]/)
  await drawer.getByRole('button', { name: '下一条' }).click()
  await expect(drawer).toContainText('样例行 15')
  await expect(dots.last()).toHaveAttribute('stroke-width', /[1-9]/)
  await page.keyboard.press('ArrowLeft')
  await expect(drawer).toContainText('样例行 6')
  await page.keyboard.press('ArrowRight')
  await drawer.getByRole('button', { name: '上一条' }).click()
  await page.keyboard.press('ArrowRight')
  await expect(drawer).toContainText('样例行 15')
  await page.keyboard.press('Escape')
  await page.getByLabel('搜索异常记录').fill('6')
  await dots.last().click()
  await expect(drawer).toContainText('此散点不在当前筛选范围内')
  await page.mouse.click(60, 220)
  await expect(drawer).toHaveCount(0)
  await expect(page.getByLabel('搜索异常记录')).toHaveValue('6')
})

test('参考范围仅取当前文件同名字段，拒绝异常统计、冲突和未验证数据，优先使用明确规则', () => {
  const inspect = (issue: object, meta: object = profile) => {
    const { anomalies } = backendDiagnosis({ profile: meta, issues: [{ row_id: '01', file: profile.file, ...issue }] }, false)
    return analyzeRow(anomalyData(anomalies).rows[0], anomalies).entries[0]
  }
  expect(inspect({ ...ph, lower_bound: -1, upper_bound: 1 }).comparison).toMatchObject({ band: { source: 'rule', lower: -1 } })
  for (const meta of [{}, { ...profile, file: 'other.csv' }, { ...profile, numeric_summary: { PH: profile.numeric_summary.ph } },
    ...[{ q3: 6 }, { count: 1 }, { median: 20 }, { q1: NaN }].map(bad => ({ ...profile, numeric_summary: { ph: { ...profile.numeric_summary.ph, ...bad } } }))]) {
    expect(typeof inspect(ph, meta).comparison).toBe('string')
  }
  expect(inspect({ ...ph, additional_evidence: [{ ...ph, actual_value: 1, anomaly_type: 'mad' }] }).comparison).toContain('冲突')
  expect(inspect({ ...regression, difference: 0 }).comparison).toContain('不一致')
  expect(inspect({ ...regression, formula: 'token=HIDDEN' }).formula).toBeUndefined()
  const review = backendDiagnosis({ profile, result: split }, true).anomalies
  expect(review.references).toBeUndefined()
  expect(anomalyData(review).rows).toEqual([])
})

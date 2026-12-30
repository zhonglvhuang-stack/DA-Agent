import { expect, test, type Page } from '@playwright/test'
import { backend, button, link, recover } from './backend-fixtures'
import { reviewPlan } from '../src/utils/reviewCounts'

test('核查分级校验文件、行标识、普通数、预测标签和画像总数，兼容无分级的旧版', () => {
  const summary = { total_rows: 2, alert_count: 1, review_count: 1, ordinary_count: 0 }
  const predictions = [{ row_id: 1, predicted_label: 1, score: 1 }, { row_id: 2, predicted_label: 0, score: 0 }]
  const issues = [{ row_id: 1, priority: 'high', file: 'test.csv' }]
  const data = { status: 'succeeded', verified: true, predictions, issues, summary }
  expect(reviewPlan(data, { rows: 2, file: 'test.csv' })?.counts).toEqual({ total: 2, high: 1, review: 1, ordinary: 0 })
  expect(reviewPlan(data, { rows: 3 })).toBeNull()
  expect(reviewPlan(data, { file: 'other.csv' })).toBeNull()
  expect(reviewPlan({ ...data, summary: { ...summary, ordinary_count: 1 } })).toBeNull()
  expect(reviewPlan({ ...data, summary: { ...summary, review_count: null } })).toBeNull()
  expect(reviewPlan({ ...data, predictions: [predictions[0], predictions[0]] })).toBeNull()
  expect(reviewPlan({ ...data, issues: [{ row_id: 2, priority: 'review' }] })).toBeNull()
  expect(reviewPlan({ ...data, summary: { total_rows: 2, alert_count: 1 } })).toBeUndefined()
})

async function openAnomalies(page: Page, id: string) {
  await recover(page, id)
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await button(page, '异常数据').click()
}

const profile = { file: 'example.csv', rows: 2, iqr_outliers: { x: 1, y: 0 } }
const evidence = { issue: 'iqr_outlier', file: 'example.csv', field: 'x', count: 1 }

test('全量标签只标记优先子集，普通核查按行标识关联，历史和实验页计数一致', async ({ page }) => {
  const result = {
    source: 'D', verified: true, status: 'succeeded',
    summary: { total_rows: 3, review_count: 2, alert_count: 1 },
    predictions: [{ row_id: '01', score: 0.2, predicted_label: 0 }, { row_id: 1, score: 0.9, predicted_label: 1 },
      { row_id: 0, score: 0.4, predicted_label: 0 }],
    issues: [
      { row_id: 1, priority: 'high', anomaly_type: 'iqr', column: 'x', actual_value: 0 },
      { row_id: '01', priority: 'review', anomaly_type: 'missing', column: 'x', actual_value: null },
    ],
  }
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result') ? {
    status: 'succeeded', profile: { file: 'test.csv', rows: 3 }, result,
  } : { status: 'succeeded' } }))
  await recover(page, 'review-levels')
  await expect(page.locator('.flow .breakdown b')).toHaveText(['3', '2', '1', '1'])
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await button(page, '异常数据').click()
  const panel = page.getByRole('region', { name: '算法检测结果' })
  await expect(panel.getByLabel('异常数据概览').locator('b')).toHaveText(['3', '2', '1', '1'])
  const scope = panel.getByLabel('记录范围')
  await scope.selectOption('high')
  const row = panel.getByRole('table', { name: '异常数据明细' }).locator('tbody tr')
  await expect(row).toHaveCount(1)
  await expect(row).toContainText('row_id 1')
  await expect(row.locator('td').nth(2)).toHaveText('0')
  await scope.selectOption('ordinary')
  await expect(row).toHaveCount(1)
  await expect(row).toContainText('row_id 01')
  await expect(row).toContainText('缺失问题')
  await expect(row.locator('td').nth(2)).toHaveText('—')
  await row.getByText('查看详情').click()
  await expect(panel.getByRole('dialog')).toContainText('普通核查 · 原始值 未提供')
  await page.keyboard.press('Escape')
  await scope.selectOption('all')
  await expect(row).toHaveCount(3)
  await link(page, '算法实验').click()
  await expect(page.getByRole('img', { name: /^异常检测散点图/ })).toHaveAccessibleName(/row_id 01.*普通核查.*row_id 1.*优先核查/)
  await button(page, '历史结果').click()
  const dialog = page.locator('.history-dialog')
  await expect(dialog.locator('.info')).toContainText('共 3 行，待核查 2 行（优先核查 1 行，普通核查 1 行）')
  await dialog.locator('.open').click()
  await expect(dialog.getByLabel('异常数据概览').locator('b')).toHaveText(['3', '2', '1', '1'])
  api.verify()
})

test('核查总数和标签冲突时不展示推算的普通核查数量', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result') ? {
    status: 'succeeded', result: {
      source: 'D', verified: true, status: 'succeeded', summary: { total_rows: 2, alert_count: 1, review_count: 2 },
      predictions: [{ row_id: 0, score: 0.8, predicted_label: 1 }, { row_id: 2, score: 0.2, predicted_label: 0 }],
      issues: [{ row_id: 0, priority: 'review', anomaly_type: 'iqr' }, { row_id: 2, priority: 'high', anomaly_type: 'lof' }],
    },
  } : { status: 'succeeded' } }))
  await openAnomalies(page, 'conflict')
  const panel = page.getByRole('region', { name: '算法检测结果' })
  await expect(panel).toContainText('已隐藏分级统计')
  await expect(panel.getByLabel('异常数据概览')).toHaveCount(0)
  await expect(panel.getByLabel('记录范围')).not.toContainText('普通核查')
  api.verify()
})

test('字段异常行数用六种颜色区分，点击柱条和重置筛选保留字段配色', async ({ page }) => {
  const fields = ['ph', 'Sulfate', 'Hardness', 'Solids', 'Chloramines', 'Trihalomethanes']
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result') ? {
    status: 'succeeded', candidate_issues: fields.map((field, i) => ({
      evidence: { ...evidence, field, row_id: i + 1 },
    })),
  } : { status: 'succeeded' } }))
  await openAnomalies(page, 'field-colors')
  const panel = page.getByRole('region', { name: 'IQR 记录定位' })
  const chart = panel.getByRole('img', { name: /^字段异常行数/ })
  const bars = chart.locator('svg path[fill]:not([fill=none])')
  const palette = () => bars.evaluateAll(nodes => nodes.map(node => node.getAttribute('fill')))
  await expect(bars).toHaveCount(6)
  const colors = await palette()
  expect(new Set(colors).size).toBe(6)
  const field = panel.getByLabel('异常字段', { exact: true })
  await bars.nth(1).click()
  // ECharts raises the hovered path above the other bars in SVG paint order.
  await page.mouse.move(0, 0)
  await expect(field).toHaveValue('Sulfate')
  await expect(panel.locator('tbody tr')).toHaveCount(1)
  await expect(chart.locator('svg path[fill="' + colors[1] + '"]')).toHaveAttribute('stroke-width', '1.5')
  await panel.getByRole('button', { name: '重置筛选' }).click()
  await expect(field).toHaveValue('')
  await expect(panel.locator('tbody tr')).toHaveCount(6)
  await page.setViewportSize({ width: 360, height: 820 })
  await expect(chart.locator('svg')).toContainText('Trihalomethanes')
  expect(await palette()).toEqual(colors)
  api.verify()
})

test('真实接口结构的统计线索按字段去重，不能从预测矩阵、模型文本或数组序号猜行', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result') ? {
    status: 'succeeded', profile, issues: [],
    candidate_issues: [
      { status: 'pending', evidence, hypothesis: 'row_id GUESS', suggestion: '核查录入来源' },
      { status: 'pending', evidence: { ...evidence, issue: 'duplicate', field: 'OTHER' } },
    ],
    result: { row_ids: ['PRED-A', 'PRED-B'], prediction: [[41], [18]], candidate_issues: [{ evidence }] },
  } : { status: 'succeeded' } }))
  await openAnomalies(page, 'summary-only')
  const summary = page.getByRole('region', { name: 'IQR 统计异常' })
  await expect(summary.locator('details')).toHaveCount(1)
  await expect(summary).toContainText('疑似离群 1 条')
  await expect(summary).toContainText('example.csv')
  await summary.locator('summary').click()
  await expect(summary).toContainText('数据画像与候选问题')
  await expect(summary).toContainText('无法定位具体记录')
  await expect(summary).toContainText('核查录入来源')
  await expect(page.locator('main')).not.toContainText(/PRED-A|GUESS|OTHER|异常分数/)
  await expect(page.getByRole('table', { name: '异常数据明细' })).toHaveCount(0)
  await expect(page.getByRole('region', { name: '算法检测结果' })).toContainText('未返回独立算法')
  await page.setViewportSize({ width: 375, height: 780 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  api.verify()
})

test('同一行 IQR 标记、D 未标记时保留各自结论，支持原行 0 和不同的源文件行号', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result') ? {
    status: 'succeeded', profile,
    candidate_issues: [{ evidence: { ...evidence, row_id: 0, source_lines: [27], q1: 2, q3: 5, upper_bound: 9.5 } }],
    original_rows: [{ file: 'example.csv', row_id: 0, values: { x: 61, y: 3 } }],
    result: { status: 'succeeded', verified: true, source: 'D', method: 'IForest',
      summary: { total_rows: 2, alert_count: 1 },
      predictions: [{ row_id: 0, predicted_label: 0, score: 0.12 }, { row_id: 27, predicted_label: 1, score: 0.91 }] },
  } : { status: 'succeeded' } }))
  await openAnomalies(page, 'two-sources')
  const stats = page.getByRole('region', { name: 'IQR 记录定位' })
  const algorithm = page.getByRole('region', { name: '算法检测结果' })
  await expect(stats.locator('tbody tr')).toHaveCount(1)
  await expect(stats.locator('tbody')).toContainText('row_id 0')
  await expect(stats.locator('tbody')).toContainText('61')
  await expect(stats).not.toContainText(/异常分数|0\.12|0\.91|50%/)
  await stats.getByRole('button', { name: '查看详情' }).click()
  const drawer = page.getByRole('dialog')
  await expect(drawer).toContainText('来源行号')
  await expect(drawer).toContainText('27')
  await expect(drawer).toContainText('上界 9.5')
  await expect(drawer.locator('.highlight')).toHaveText('61')
  await page.keyboard.press('Escape')
  await expect(algorithm).toContainText('IForest')
  await expect(algorithm).toContainText('D 的检测结果')
  await expect(algorithm.getByLabel('异常数据概览')).toContainText('50.0%')
  await expect(algorithm.locator('tbody tr')).toHaveCount(1)
  await expect(algorithm.locator('tbody')).toContainText('row_id 27')
  await algorithm.getByLabel('记录范围').selectOption('all')
  await expect(algorithm.locator('tbody tr').filter({ hasText: 'row_id 0' })).toContainText('未标记')
  await expect(algorithm.locator('tbody')).not.toContainText('IQR')
  await page.setViewportSize({ width: 390, height: 860 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  api.verify()
})

test('D 的主证据和补充方法共用一条预测，详情沿用表格来源并隔离其他行', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result') ? {
    status: 'succeeded', profile, result: {
      source: 'D', verified: true, status: 'succeeded', summary: { total_rows: 2, alert_count: 1 },
      predictions: [{ row_id: 'R1', score: 1, predicted_label: 1 }, { row_id: 'R2', score: 0, predicted_label: 0 }],
      issues: [{ row_id: 'R1', column: 'x', actual_value: 75, priority: 'high', score: 1,
        anomaly_type: 'iqr', method: 'iqr', additional_evidence: [
          { method: 'mad', column: 'x', note: 'UNPUBLISHED' }, { method: 'mad', column: 'x' },
          { method: 'UNLISTED', column: 'x' },
        ] }],
    },
  } : { status: 'succeeded' } }))
  await openAnomalies(page, 'corroborating-methods')
  const panel = page.getByRole('region', { name: '算法检测结果' })
  await expect(panel.locator('tbody tr')).toHaveCount(1)
  await panel.getByRole('button', { name: '查看详情' }).click()
  const detail = page.getByRole('dialog')
  await expect(detail).toContainText('example.csv')
  await expect(detail).toContainText('主要依据 · IQR')
  await expect(detail.getByText(/补充依据 · MAD/)).toHaveCount(1)
  await expect(detail).not.toContainText(/UNPUBLISHED|UNLISTED/)
  await expect(detail).toContainText('未返回对应记录')
  api.verify()
})

test('候选问题按文件和行标识区分，只把明确的数值关联到单条记录', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result') ? {
    status: 'succeeded', candidate_issues: [
      { evidence: { ...evidence, source_lines: [7], actual_value: 0 } },
      { evidence: { ...evidence, row_id: 7, actual_value: 51 } },
      { evidence: { ...evidence, file: 'second.csv', row_ids: [7, 8], count: 2, actual_value: 9999 } },
      { status: 'rejected', evidence: { ...evidence, row_id: 'REJECTED' } },
    ],
  } : { status: 'succeeded' } }))
  await openAnomalies(page, 'direct')
  const table = page.getByRole('table', { name: '异常数据明细' })
  const rows = table.locator('tbody tr')
  await expect(rows).toHaveCount(4)
  await expect(rows.filter({ hasText: '源文件行 7' }).locator('td').nth(2)).toHaveText('0')
  await expect(rows.filter({ hasText: 'example.csv' }).filter({ hasText: 'row_id 7' }).locator('td').nth(2)).toHaveText('51')
  await expect(table).not.toContainText(/9999|REJECTED/)
  api.verify()
})

test('仅有画像、字段数量冲突、待复核与切换任务不泄漏旧证据', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    const task = path.split('/')[3]
    const status = task === 'review' ? 'needs_review' : 'succeeded'
    return route.fulfill({ json: !path.endsWith('/result') ? { status } : {
      status, profile: task === 'clean' ? { rows: 2, iqr_outliers: { y: 0, z: -1 } } : profile,
      candidate_issues: task === 'conflict' || task === 'review'
        ? [{ evidence: { ...evidence, count: 2 }, suggestion: 'token=PRIVATE-TEST' }] : [],
    } })
  })
  for (const task of ['profile-only', 'conflict', 'review', 'clean']) {
    await openAnomalies(page, task)
    const summary = page.getByRole('region', { name: 'IQR 统计异常' })
    if (task === 'profile-only') await expect(summary).toContainText('疑似离群 1 条')
    if (task === 'conflict') await expect(summary).toContainText('数量待核对')
    if (task === 'review' || task === 'clean') {
      await expect(page.locator('main')).toContainText(task === 'review' ? '任务待复核' : '暂无可展示的异常记录')
      await expect(summary).toHaveCount(0)
      await expect(page.locator('main')).not.toContainText('example.csv')
    }
    await expect(page.locator('main')).not.toContainText('PRIVATE-TEST')
    await link(page, '工作台').click()
  }
  api.verify()
})

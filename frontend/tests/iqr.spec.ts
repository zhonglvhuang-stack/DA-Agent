import { expect, test, type Page } from '@playwright/test'
import { backend, button, link, recover } from './backend-fixtures'

async function openAnomalies(page: Page, id: string) {
  await recover(page, id)
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await button(page, '异常数据').click()
}

const profile = { file: 'example.csv', rows: 2, iqr_outliers: { x: 1, y: 0 } }
const evidence = { issue: 'iqr_outlier', file: 'example.csv', field: 'x', count: 1 }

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

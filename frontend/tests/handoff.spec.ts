import { test, expect, type Page } from '@playwright/test'
import { backend, button, link, recover } from './backend-fixtures'

function sample(id: string) {
  const file = id + '.csv'
  return { case_id: id, file,
    profile: { case_id: id, file, row_count: 2, column_count: 1, missing_cells: 1,
      duplicate_summary: { duplicate_rows: 0, duplicate_groups: 0 },
      columns: [{ name: '金额', dtype: 'number', null_count: 1, unique_count: 1 }] },
    issues: [{ issue_type: 'missing_values', severity: 'high', issue_id: 'ISS-001',
      description: '金额缺失', evidence: { file, column: '金额', row_ids: [0], source_lines: [41] } }],
    original_rows: [{ row_id: '08', values: { 金额: '900' } }, { row_id: 0, values: { 金额: null } }],
  }
}

async function read(page: Page, cases: unknown[]) {
  await page.getByLabel('交接文件').setInputFiles({ name: 'b-handoff.json', mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({ format: 'da-b-handoff-1', cases })) })
}

test('B 画像与诊断保留案例，行标识 0 与物理行号分开，切换和坏文件无旧结果', async ({ page }) => {
  const api = await backend(page)
  await link(page, '数据画像').click()
  await page.getByText('查看 B 的交接数据').click()
  await read(page, [sample('alpha'), sample('beta')])
  await expect(page.getByRole('img', { name: /^字段缺失率/ })).toHaveAccessibleName(/金额 50\.0%/)
  await page.getByRole('button', { name: /缺失值.*1 项/ }).click()
  await expect(page.getByLabel('筛选问题类型')).toHaveValue('缺失值')
  await button(page, '查看证据').click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('alpha.csv')
  await expect(dialog).toContainText('41')
  await expect(dialog.getByRole('cell')).toHaveText(['0', '空值'])
  await page.keyboard.press('Escape')
  await page.getByLabel('选择交接案例').selectOption('beta')
  await button(page, '查看证据').click()
  await expect(dialog).toContainText('beta.csv')
  await expect(dialog).not.toContainText('alpha.csv')
  await page.keyboard.press('Escape')
  const bad = sample('bad')
  bad.issues[0].evidence.row_ids = [41]
  await read(page, [bad])
  await expect(page.getByRole('alert')).toContainText('未能读取')
  await expect(button(page, '查看证据')).toHaveCount(0)
  await expect(page.locator('main')).not.toContainText('beta.csv')
  await page.getByText('返回当前工作区').click()
  await expect(page.locator('main')).toContainText('尚未选择后端任务')
  api.verify()
})

test('B 交接文件重复行标识被拒，窄屏按原始标识定位，刷新不会保留导入结果', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 })
  await page.goto('/diagnosis?source=b')
  const duplicate = sample('duplicate')
  duplicate.original_rows[0].row_id = 0
  await read(page, [duplicate])
  await expect(page.getByRole('alert')).toContainText('未能读取')
  await read(page, [sample('QA-0123456789'.repeat(5))])
  await button(page, '查看证据').click()
  await expect(page.getByRole('dialog')).toContainText('已定位 1 / 1 条')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await page.reload()
  await expect(page.locator('main')).toContainText('b-handoff.json')
  await expect(page.locator('main')).not.toContainText('QA-0123456789')
})

test('C 原生缺失只展示逐格预测，位置索引不代替 row_id，未通过检查时屏蔽结果', async ({ page }) => {
  let passed = true
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result') ? {
    status: 'succeeded', result: { report: { mode: 'real_completion', status: 'succeeded', method: 'TensorLy CP-ALS',
      validation: { predictions_finite: passed }, imputed_cell_count: 1, missing_rate: 0.1,
      imputed_cells: [{ row_position: 12, row_id: 'R090', column_name: '金额', predicted_value: 7.5 }],
      metrics: { mae: 0.333, rmse: 0.555 } } } } : { status: 'succeeded' } }))
  await recover(page, 'complete-test')
  await page.getByRole('link', { name: '查看任务结果' }).waitFor()
  await link(page, '算法实验').click()
  await expect(page.getByRole('img', { name: /^补全前后热力图/ })).toHaveAccessibleName(/row_id R090 补全前 缺失 → 补全后 7.5/)
  await expect(page.locator('main')).not.toContainText(/遮蔽率 10%|row_id 12/)
  await link(page, '实验评测').click()
  await expect(page.locator('main')).not.toContainText(/0\.333|0\.555/)
  passed = false
  await button(page, '重新查询').click()
  await expect(page.locator('main')).toContainText('未通过专项验证')
  await link(page, '算法实验').click()
  await expect(page.getByRole('img', { name: /^补全前后热力图/ })).toHaveCount(0)
  api.verify()
})

test('D 全量预测和复核证据分开，预测标签不开放效果指标', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result') ?
    { status: 'succeeded', result: { status: 'succeeded', verified: true, summary: { total_rows: 2, alert_count: 1, review_count: 1 },
      predictions: [{ row_id: 0, predicted_label: 0, score: 0 }, { row_id: 'x', predicted_label: 1, score: 1.2 }],
      issues: [{ row_id: 'x', priority: 'high', anomaly_type: 'formula_violation', column: 'amount',
        actual_value: 14, expected_value: 11, difference: 3, score: 1.2 }], metrics: { f1: 0.7654 } } }
    : { status: 'succeeded' } }))
  await recover(page, 'anomaly-test')
  await page.getByRole('link', { name: '查看任务结果' }).waitFor()
  await link(page, '算法实验').click()
  await expect(page.getByRole('img', { name: /^异常检测散点图/ })).toHaveAccessibleName(/row_id 0.*row_id x 异常分数 1.2.*优先核查/)
  await link(page, '智能诊断').click()
  await button(page, '查看证据').click()
  await expect(page.getByRole('dialog')).toContainText('实际值 14')
  await page.keyboard.press('Escape')
  await link(page, '实验评测').click()
  await expect(page.locator('main')).not.toContainText('0.7654')
  api.verify()
})

import { expect, test } from '@playwright/test'
import { backend, button, link, recover } from './backend-fixtures'

const cells = [
  { row_id: 0, column_name: '金额', predicted_value: 0 },
  { row_id: 0, column_name: '折扣', predicted_value: 0.012345678901 },
  ...Array.from({ length: 11 }, (_, i) => ({ row_id: 'A' + i, column_name: '金额', predicted_value: i + 1 })),
]
const result = {
  source: 'C', status: 'succeeded', mode: 'real_completion', method: 'TensorLy',
  validation: { predictions_finite: true }, imputed_cell_count: cells.length, imputed_cells: cells,
}

test('真实补全明细保留行标识 0、同一行多字段和完整精度，筛选、翻页、切换任务不串数据', async ({ page }) => {
  const api = await backend(page, async (route, path, verb) => {
    expect(verb).toBe('GET')
    const status = path.includes('hold-cells') ? 'needs_review' : 'succeeded'
    return route.fulfill({ json: path.endsWith('/result') ? { status, result } : { status } })
  })
  await recover(page, 'fill-cells')
  const area = page.getByRole('region', { name: '补全明细', exact: true })
  const rows = area.getByRole('table').locator('tbody tr')
  await expect(area).toContainText('共补全 13 个单元格，涉及 12 行、2 个字段')
  await expect(rows).toHaveCount(6)
  await expect(rows.first().locator('td')).toHaveText(['0', '金额', '缺失', '0'])
  await button(page, '下一页补全明细').click()
  await expect(rows.first()).toContainText('A4')
  await page.getByLabel('补全明细页码').selectOption({ index: 2 })
  await expect(rows).toHaveCount(1)
  await expect(rows.first()).toContainText('A10')
  await area.getByRole('button', { name: /折扣/ }).click()
  await expect(rows.first().locator('td')).toHaveText(['0', '折扣', '缺失', '0.012345678901'])
  await area.getByLabel('查找补全行标识').fill('A1')
  await expect(area).toContainText('没有符合条件')
  await button(page, '清空筛选').click()
  await area.getByLabel('查找补全行标识').fill('0')
  await expect(rows).toHaveCount(2)
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await page.getByRole('link', { name: '查看补全明细' }).click()
  await expect(rows).toHaveCount(6)
  await page.setViewportSize({ width: 360, height: 810 })
  await expect(area).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await page.setViewportSize({ width: 1440, height: 960 })
  await link(page, '工作台').click()
  await recover(page, 'hold-cells')
  await expect(page.locator('main')).toContainText('待复核')
  await expect(area).toHaveCount(0)
  await link(page, '算法实验').click()
  await expect(area).toHaveCount(0)
  await expect(page.locator('main')).not.toContainText('0.012345678901')
  api.verify()
})

test('缺少标识、数量或坐标冲突时不推测补全位置，遮蔽评测单独处理', async ({ page }) => {
  const cell = { ...cells[0], row_position: 2, column_position: 0 }
  const single = { ...result, imputed_cell_count: 1, imputed_cells: [cell] }
  const overrides = [
    { imputed_cell_count: 2 }, { imputed_cell_count: 2, imputed_cells: [cell, cell] },
    { imputed_cells: [{ ...cell, row_id: undefined }] }, { row_ids: [0, 1, 2] },
    { feature_names: ['数量'] }, { prediction: [[0], [0], [12]] }, { imputed_cells: undefined },
  ]
  const api = await backend(page, async (route, path) => {
    const id = path.split('/')[3]
    const override = id === 'controlled' ? { mode: 'controlled_completion' }
      : id === 'empty' ? { imputed_cell_count: 0, imputed_cells: [] } : overrides[Number(id.slice(4))]
    return route.fulfill({ json: path.endsWith('/result') ? { status: 'succeeded', result: { ...single, ...override } }
      : { status: 'succeeded' } })
  })
  const area = page.getByRole('region', { name: '补全明细', exact: true })
  for (const i of overrides.keys()) {
    await recover(page, 'bad-' + i)
    await expect(area).toContainText(/无法核对|未返回逐格补全明细/)
    await expect(area.getByRole('table')).toHaveCount(0)
  }
  await recover(page, 'empty')
  await expect(area).toContainText('没有补全任何单元格')
  await recover(page, 'controlled')
  await page.getByRole('link', { name: '查看任务结果' }).waitFor()
  await expect(area).toHaveCount(0)
  api.verify()
})

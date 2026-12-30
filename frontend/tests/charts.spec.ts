import { expect, test, type Page } from '@playwright/test'
import { backend, button, link, recover } from './backend-fixtures'
import { chartColors, pointColors, rankedFieldColors } from '../src/utils/chartStyle'

// Synthetic data only. The preview is deliberately reversed and partial.
const ids = [0, 'R02', 'R03', 'R04', 'R05', 'R06', 'R07', 'R08', 'R09', 'R10', 'R11', 'R12']
const observed = [0, 62, 74, 53, 83, 81, 73, 79, 86, 87, 81, 69]
const scores = [0, .31, .91, .62, .24, .39, .32, .19, .83, .44, .21, .33]
const fixture = {
  has_ground_truth: true,
  profile: {
    row_count: 100, columns: [
      { name: '学生编号', missing_count: 0 }, { name: '成绩', missing_count: 18 },
      { name: '地区', missing_rate: .125 }, { name: '入学日期', missing_count: 4 },
    ],
    preview: ids.map((row_id, i) => ({ row_id, file: 'marks.csv', values: { 成绩: observed[i], 组别: i % 2 ? '甲' : '乙' } })).reverse(),
  },
  issues: [
    { type: 'missing', field: '成绩', row_id: 'R03' }, { type: 'duplicate', field: '编号', row_ids: [0, 'R02'] },
    { type: 'missing', field: '地区', row_id: 'R09' }, { type: 'outlier', field: '成绩', row_id: 'R03' },
    { type: 'outlier', field: '成绩', row_id: 'R09' }, { type: 'format_error', field: '入学日期', row_id: 'R12' },
  ],
  completion: {
    field: '成绩', unit: '分', file: 'marks.csv',
    runs: [.1, .2, .3].map((missing_rate, i) => ({
      method: 'TensorLy', missing_rate, row_ids: ids, before: observed,
      mask: ids.map((_, j) => [2, 6, 9].slice(0, i + 1).includes(j)),
      after: observed.map((n, j) => [2, 6, 9].slice(0, i + 1).includes(j) ? n - 1 : n),
    })),
  },
  anomaly: { field: '成绩', file: 'marks.csv', threshold: .8, method: 'Isolation Forest',
    points: ids.map((row_id, i) => ({ row_id, value: observed[i], score: scores[i], is_anomaly: scores[i] > .8 })) },
  comparison: [
    { method: '均值法', mae: 4.25, rmse: 5.92 }, { method: 'TensorLy', mae: 1.72, rmse: 2.41 },
    { method: 'IQR', precision: .67, recall: .5, f1: .57 },
    { method: 'Isolation Forest', precision: .8, recall: .75, f1: .77 },
  ],
  benchmark_summary: [
    { dataset: '模拟基准', missing_rate: .1, method: '均值法', mae: 4.8, rmse: 5.96 },
    { dataset: '模拟基准', missing_rate: .1, method: 'TensorLy', mae: 1.43, rmse: 2.01 },
    { dataset: '模拟基准', missing_rate: .3, method: 'TensorLy', mae: 3.22, rmse: 4.31 },
  ],
}

const image = (page: Page, name: RegExp) => page.getByRole('img', { name })
async function query(page: Page, id = 'demo-charts') {
  await recover(page, id)
  await page.getByRole('link', { name: '查看任务结果', exact: true }).waitFor()
}
async function visit(page: Page, name: string) {
  if (await button(page, '打开导航').isVisible()) await button(page, '打开导航').click()
  await link(page, name).click()
}
async function simulate(page: Page, result: object = fixture) {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result')
    ? { result } : { status: 'completed' } }))
  await query(page)
  return api
}

test('字段缺失率分页配色、零值和满刻度均与实际统计一致', async ({ page }) => {
  const names = ['ph', 'Hardness', 'Solids', 'Chloramines', 'Sulfate', 'Conductivity', 'Organic_carbon', 'Trihalomethanes']
  const counts = [15, 0, 100, 0, 24, 0, 0.01, 5]
  const api = await simulate(page, {
    profile: { row_count: 10000, columns: names.map((name, i) => ({ name, missing_count: 100 * counts[i] })) },
    issue_counts: { missing: 1, outlier: 999 },
  })
  await visit(page, '数据画像')
  const chart = image(page, /^字段缺失率/)
  const dots = chart.locator('svg text').filter({ hasText: /^[●○]$/ })
  const colors = () => dots.evaluateAll(nodes => nodes.map(node => node.getAttribute('fill')))
  await expect(dots).toHaveCount(6)
  await expect(dots).toHaveText(['●', '○', '●', '○', '●', '○'])
  const first = await colors()
  expect(new Set(first).size).toBe(6)
  const widths = await Promise.all(first.map(color => chart.locator('svg path[fill="' + color + '"]')
    .evaluate(el => el.getBoundingClientRect().width)))
  expect(widths[2]).toBeGreaterThan(0)
  expect(widths.map(width => Math.round(100 * width / widths[2]))).toEqual(counts.slice(0, 6))
  await expect(chart.locator('svg')).toContainText('100.0%')
  await page.setViewportSize({ width: 360, height: 820 })
  await button(page, '下一组字段').click()
  await expect(dots).toHaveCount(2)
  await expect(dots).toHaveText(['●', '●'])
  await expect(chart.locator('svg')).toContainText('<0.1%')
  await expect(chart.locator('svg')).toContainText('Trihalomethanes')
  expect(new Set([...first, ...await colors()]).size).toBe(8)
  await button(page, '上一组字段').click()
  await expect(dots).toHaveCount(6)
  expect(await colors()).toEqual(first)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  api.verify()
})

test('字段排行沿用画像中的颜色，宽表和未收录字段在同一组内避免撞色', () => {
  const columns = Array.from({ length: chartColors.length + 1 }, (_, i) => 'field' + i)
  const names = [columns[4], columns[1], columns[0], columns.at(-1)!, 'extra']
  const colors = rankedFieldColors(names, columns)
  expect(colors.get(columns[4])).toBe(chartColors[4])
  expect(colors.get(columns[1])).toBe(chartColors[1])
  expect(new Set(colors.values()).size).toBe(names.length)
  expect(rankedFieldColors([...names].reverse(), columns)).toEqual(colors)
})

test('样例画像按全表和问题数独立统计，图例跳转、补全证据和检测说明跟随选择', async ({ page }) => {
  await page.goto('/profile')
  await button(page, '数据分布').click()
  const groups = image(page, /^记录数/).locator('svg path[fill]:not([fill=none])')
  await expect(groups).toHaveCount(4)
  expect(new Set(await groups.evaluateAll(nodes => nodes.map(node => node.getAttribute('fill')))).size).toBe(4)
  await button(page, '字段统计').click()
  await expect(image(page, /^字段缺失率/)).toHaveAccessibleName(/订单金额 11\.1%/)
  await expect(image(page, /^问题分布/)).toHaveAccessibleName(/缺失值 2 项/)
  await page.getByRole('button', { name: /缺失值.*2 项/ }).click()
  await expect(page.getByLabel('筛选问题类型')).toHaveValue('缺失值')
  await expect(button(page, '查看证据')).toHaveCount(2)
  await visit(page, '算法实验')
  await page.getByLabel('补全方案').selectOption({ index: 1 })
  await page.getByLabel('只看缺失或遮蔽').check()
  await expect(image(page, /^补全前后热力图/)).toHaveAccessibleName(/中位数.*第 3 行.*补全后 160.*第 12 行.*补全后 160/)
  await button(page, '下一条数据').click()
  await page.getByRole('link', { name: '定位证据' }).click()
  await expect(page.getByRole('heading', { name: '第 12 行 · 缺失值' })).toBeVisible()
  await page.keyboard.press('Escape')
  await visit(page, '算法实验')
  await button(page, '异常检测').click()
  await expect(page.locator('.callout')).toContainText('第 6、15 行')
  await page.getByLabel('检测方案').selectOption({ index: 1 })
  await expect(page.locator('.callout')).toContainText('3σ 法')
  await expect(page.locator('.callout')).not.toContainText('四分位距法')
})

test('后端画像只用显式统计，按清单定位，预览行数不充当分母', async ({ page }) => {
  const api = await simulate(page)
  await visit(page, '数据画像')
  await expect(image(page, /^字段缺失率/)).toHaveAccessibleName(/学生编号 0.0%.*成绩 18.0%.*地区 12.5%/)
  await expect(page.getByText(/全表 100 行/)).toBeVisible()
  await expect(image(page, /^问题分布/)).toHaveAccessibleName(/缺失值 2 项.*重复记录 1 项.*异常数值 2 项.*格式错误 1 项/)
  await page.getByRole('button', { name: /异常数值.*2 项/ }).click()
  await expect(page.getByLabel('筛选问题类型')).toHaveValue('异常数值')
  await expect(button(page, '查看证据')).toHaveCount(2)
  api.verify()
})

test('窄屏遮蔽、分组翻页和散点定位使用原行标识，正确处理标识 0', async ({ page }) => {
  const api = await simulate(page)
  await page.setViewportSize({ width: 360, height: 810 })
  await visit(page, '算法实验')
  const matrix = image(page, /^补全前后热力图/)
  await expect(matrix).toHaveAccessibleName(/遮蔽率 10%.*row_id 0 补全前 0 分.*row_id R03 补全前 已遮蔽.*补全后 73 分/)
  await page.getByLabel('补全方案').selectOption({ index: 2 })
  await button(page, '下一组').first().click()
  await expect(matrix).toHaveAccessibleName(/遮蔽率 30%.*row_id R07 补全前 已遮蔽.*row_id R10 补全前 已遮蔽/)
  await page.getByLabel('只看缺失或遮蔽').check()
  await expect(page.getByLabel('选择补全记录').locator('option')).toHaveText(['row_id R03', 'row_id R07', 'row_id R10'])
  await button(page, '定位原始记录').first().click()
  await expect(page.locator('.record')).toContainText('marks.csv · R03')
  await expect(page.locator('.matched')).toContainText('74')
  await page.getByLabel('选择检测记录').selectOption({ index: 0 })
  await button(page, '定位原始记录').click()
  await expect(page.locator('.record').last()).toContainText('marks.csv · 0')
  await page.getByLabel('只看疑似异常').check()
  await expect(image(page, /^异常检测散点图/)).toHaveAccessibleName(/R03 异常分数 0\.91.*R09 异常分数 0\.83/)
  await expect(page.getByLabel('选择检测记录').locator('option')).toHaveCount(2)
  await expect(page.locator('.record')).toHaveCount(1)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  api.verify()
})

test('当前任务与独立基准实时切换，检测指标只读明确真值，切换案例清空图表', async ({ page }) => {
  const api = await simulate(page)
  await visit(page, '实验评测')
  await expect(image(page, /^MAE.*均值法 4\.25/)).toHaveAccessibleName(/TensorLy 1.72.*RMSE.*5.92.*2.41/)
  for (const color of chartColors.slice(0, 2)) {
    // Two methods and one legend marker share each metric's color.
    await expect(image(page, /^MAE.*均值法 4\.25/).locator('svg path[fill="' + color + '"]')).toHaveCount(3)
  }
  await expect(image(page, /^精确率/)).toHaveAccessibleName(/IQR 67.*Isolation Forest 80.*F1.*Isolation Forest 77/)
  await expect(image(page, /^MAE.*均值法 4\.8/)).toHaveAccessibleName(/TensorLy 1\.43/)
  await page.getByLabel('基准评测范围').selectOption({ index: 1 })
  await expect(image(page, /^MAE，TensorLy 3\.22/)).toHaveAccessibleName(/RMSE，TensorLy 4\.31/)
  await expect(image(page, /^MAE.*均值法 4\.8/)).toHaveCount(0)
  await visit(page, '工作台')
  await page.locator('#online-case').selectOption('demo_02')
  await visit(page, '实验评测')
  await expect(page.getByText(/尚未选择后端任务/)).toBeVisible()
  await expect(page.locator('.visual')).toHaveCount(0)
  api.verify()
})

test('只有局部预览或未对齐数组时不编造图表，不凭阈值打标，无真值只展示补全误差', async ({ page }) => {
  const api = await simulate(page, {
    ...fixture, has_ground_truth: false,
    profile: { preview: fixture.profile.preview, columns: [{ name: '成绩', missing_count: 4 }] },
    issue_counts: { missing: 10, duplicate: 3 },
    completion: { row_ids: ids, before: observed, after: [1, 2] },
    anomaly: { threshold: 0.3, points: [{ row_id: 'X', score: 0.95 }, { value: 19 }] },
  })
  await visit(page, '数据画像')
  await expect(image(page, /^问题分布/)).toHaveAccessibleName(/缺失值 10 项.*重复记录 3 项/)
  await expect(page.getByRole('button', { name: /缺失值.*10 项/ })).toBeDisabled()
  await expect(image(page, /^字段缺失率/)).toHaveCount(0)
  await visit(page, '算法实验')
  await expect(image(page, /^异常检测散点图/)).toHaveAccessibleName(/row_id X 异常分数 0.95 · 未提供标记/)
  await expect(image(page, /^异常检测散点图/).locator('svg path[fill="' + pointColors.unknown + '"]')).toHaveCount(1)
  await expect(image(page, /^补全前后热力图/)).toHaveCount(0)
  await expect(page.getByLabel('只看疑似异常')).toHaveCount(0)
  await expect(button(page, '定位原始记录')).toHaveCount(0)
  await visit(page, '实验评测')
  await expect(image(page, /^MAE/)).toHaveCount(2)
  await expect(page.getByText(/未确认异常检测所需的真值标签/)).toBeVisible()
  await expect(page.getByRole('main')).not.toContainText(/F1|精确率|召回率|0\.77/i)
  await expect(page.locator('.metric-chart')).toHaveCount(0)
  api.verify()
})

test('待复核、验证未通过两种状态均不渲染图表和算法数值', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result')
    ? { result: { ...fixture, ...(path.endsWith('/hold/result') ? { status: 'needs_review' } : { verification: { passed: false } }) } }
    : { status: 'completed' } }))
  for (const id of ['hold', 'fail']) {
    await query(page, id)
    for (const name of ['数据画像', '算法实验', '实验评测']) {
      await visit(page, name)
      await expect(page.getByText(id === 'hold' ? /结果待复核/ : /任务未成功/)).toBeVisible()
      await expect(page.locator('.visual')).toHaveCount(0)
      await expect(page.getByRole('main')).not.toContainText(/TensorLy|marks\.csv|Isolation Forest|4\.31/)
    }
    await visit(page, '工作台')
  }
  api.verify()
})

test('公开时间线按需加载，工具计数与执行分开，错误编号不覆盖已有进度', async ({ page }) => {
  let reads = 0
  const api = await backend(page, async (route, path) => {
    if (path.endsWith('/timeline')) return route.fulfill({ json: {
      task_id: ++reads === 1 ? 'flow' : 'wrong-id',
      timeline: {
        stages: [{ name: reads === 1 ? '检查原始行号' : '错误任务', status: 'completed', duration_ms: 150 }],
        tool_stats: { map_rows: 3 }, trace: '内部细节',
      },
    } })
    return route.fulfill({ json: path.endsWith('/result') ? { summary: '已完成' }
      : { status: 'completed', plan: ['核对预览范围'] } })
  })
  await query(page, 'flow')
  await page.getByRole('link', { name: '查看执行过程' }).click()
  await expect(page.getByText('核对预览范围')).toBeVisible()
  expect(reads).toBe(0)
  await button(page, '读取后端时间线').click()
  await expect(page.getByText(/map_rows 3 次/)).toBeVisible()
  await expect(page.getByText('检查原始行号')).toBeVisible()
  await button(page, '读取后端时间线').click()
  await expect(page.getByRole('alert')).toContainText('任务编号不一致')
  await expect(page.getByText('核对预览范围')).toBeVisible()
  await expect(page.getByText('检查原始行号')).toBeVisible()
  await expect(page.getByRole('main')).not.toContainText(/内部细节|错误任务/)
  expect(api.calls.filter(name => name.endsWith('/trace'))).toHaveLength(0)
  api.verify()
})

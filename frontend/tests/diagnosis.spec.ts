import { test, expect, type Page } from '@playwright/test'
import { backend, button, link, recover } from './backend-fixtures'

async function openResult(page: Page, id: string) {
  await recover(page, id)
  await page.getByRole('link', { name: '查看任务结果', exact: true }).click()
  await expect(page.getByRole('heading', { name: '智能诊断', exact: true })).toBeVisible()
}

const fixture = {
  diagnosis: {
    issues: [
      { issue_id: 'Q-01', issue_type: 'missing_value', severity: 'high', field: 'grade',
        description: '成绩列存在空值', suggestion: '核对登记表后再决定是否补全。' },
      { issue_id: 'Q-02', issue_type: 'duplicate', severity: 'medium', field: 'order_id',
        evidence: { file: 'scores.csv', row_ids: ['a1', '001'], reason: '订单编号相同' } },
      { issue_id: 'Q-03', issue_type: 'format_error', severity: 'low', field: 'date',
        evidence: { file: 'dates.csv', statistics: { invalid_count: 6, total: 40 }, expected_type: 'YYYY-MM-DD' } },
      { issue_id: 'Q-04', issue_type: 'outlier', severity: 'high', field: 'amount',
        row_id: 'same', evidence: { rule: '超过上界', upper_bound: 100 } },
    ],
    evidence: [{ issue_id: 'Q-01', file: 'scores.csv', row_ids: [0, 'b-7', 'unknown', 0], missing_count: 3 }],
  },
  profile: { preview: [
    { file: 'scores.csv', row_id: 'b-7', values: { student: '乙', grade: null } },
    { file: 'elsewhere.csv', row_id: 0, grade: 98, student: '其他文件' },
    { file: 'scores.csv', row_id: '001', order_id: 'A-12' },
    { file: 'scores.csv', row_id: 'a1', order_id: 'A-12' },
    { file: 'scores.csv', row_id: 0, values: { student: '甲', grade: null } },
    { file: 'left.csv', row_id: 'same', amount: 121 }, { file: 'right.csv', row_id: 'same', amount: 313 },
  ] },
  plan: { steps: [{ name: '拟补全成绩', tool: 'planned_only', status: 'success' }] },
  tool_calls: [
    { name: '读取字段', tool: 'load_schema', status: 'completed', duration_ms: 0, input_summary: { case_id: 'demo_01', token: '禁止显示' } },
    { name: '检查缺失', tool_name: 'missing_check', status: 'succeeded', elapsed_ms: 1250, params: { field: 'grade', seed: 0, password: '禁止显示' },
      output: '禁止显示', arguments: '禁止显示', description: '核对成绩空值' },
  ],
  verification: { passed: true, conclusion: '文件和行标识一致', duration_ms: 37 },
  trace: '禁止显示',
}

test('诊断组合筛选，按来源和稳定标识定位多行，未命中和同名冲突不猜测', async ({ page }) => {
  const api = await backend(page, async (r, path) => r.fulfill({ json: path.endsWith('/result') ? { data: { result: fixture } } : { status: 'done' } }))
  await openResult(page, 'located')
  const issues = page.getByRole('table', { name: '问题清单' })
  await expect(issues.getByRole('row')).toHaveCount(5)
  await page.getByLabel('筛选严重程度').selectOption('高')
  await expect(issues.getByRole('row')).toHaveCount(3)
  await page.getByLabel('筛选问题类型').selectOption('缺失值')
  await button(page, '查看证据').click()
  const panel = page.getByRole('dialog')
  await expect(panel).toContainText('scores.csv')
  await expect(panel).toContainText('已定位 2 / 3 条')
  await expect(panel).toContainText('unknown · 未返回对应记录')
  await expect(panel).toContainText('核对登记表')
  const rows = panel.getByRole('table').getByRole('row')
  await expect(rows.nth(1)).toContainText('甲')
  await expect(rows.nth(2)).toContainText('乙')
  await expect(panel.locator('.highlight')).toHaveCount(2)
  await expect(panel).not.toContainText('其他文件')
  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
  await expect(button(page, '查看证据')).toBeFocused()
  await button(page, '清除筛选').click()
  await button(page, '查看证据').nth(1).click()
  await expect(panel).toContainText('已定位 2 / 2 条')
  await expect(panel.getByRole('table')).toContainText('001')
  await button(page, '下一条证据').click()
  await expect(panel).toContainText('格式错误数 6')
  await expect(panel).toContainText('YYYY-MM-DD')
  await expect(panel.getByRole('table')).toHaveCount(0)
  await button(page, '下一条证据').click()
  await expect(panel).toContainText('标识不唯一')
  await expect(panel.getByRole('table')).toHaveCount(0)
  await button(page, '关闭证据详情').click()
  await button(page, '证据定位').click()
  await expect(page.getByRole('heading', { name: /异常数值/ })).toBeVisible()
  await link(page, '工作台').click()
  await page.locator('#online-case').selectOption('demo_02')
  await link(page, '智能诊断').click()
  await expect(page.locator('main')).not.toContainText(/scores.csv|缺失值|planned_only/)
  expect(api.calls.some(c => c.includes('/trace'))).toBe(false)
  api.verify()
})

test('区分模型规划、实际工具与验证，步骤可展开且不泄露原始参数', async ({ page }) => {
  const api = await backend(page, async (r, path) => r.fulfill({ json: path.endsWith('/result') ? { result: fixture } : { status: 'succeeded' } }))
  await openResult(page, 'timeline')
  await page.getByText('查看任务结果字段').click()
  await expect(page.locator('pre')).not.toContainText('禁止显示')
  await button(page, '执行过程').click()
  const plan = page.getByRole('region', { name: '模型规划' })
  const calls = page.getByRole('region', { name: '实际执行' })
  const verification = page.getByRole('region', { name: '结果验证' })
  await plan.locator('summary').click()
  await expect(plan).toContainText('拟用工具')
  await expect(plan).toContainText('已规划')
  await expect(plan).not.toContainText('已完成')
  await expect(calls).not.toContainText('planned_only')
  await expect(calls.locator('li')).toHaveCount(2)
  await calls.locator('summary').last().click()
  await expect(calls).toContainText('0 毫秒')
  await expect(calls).toContainText('1.25 秒')
  await expect(calls).toContainText('missing_check')
  await expect(calls).toContainText('seed = 0')
  await verification.locator('summary').click()
  await expect(verification).toContainText('文件和行标识一致')
  await expect(page.locator('main')).not.toContainText('禁止显示')
  expect(api.calls.some(c => c.includes('/trace'))).toBe(false)
  api.verify()
})

test('待复核只显示诊断依据，刷新同一任务时清除旧抽屉和记录', async ({ page }) => {
  let review = false
  const api = await backend(page, async (r, path) => r.fulfill({ json: path.endsWith('/result')
    ? { result: review ? { ...fixture, status: 'needs_review', preview: [{ row_id: 0, raw: '内部数据' }],
      tool_calls: [{ name: '检查规则', input_summary: '内部参数', description: '内部处理结果', status: 'success' }],
      verification: { status: 'needs_review', reason: '请确认原件' } } : fixture }
    : { status: 'succeeded' } }))
  await openResult(page, 'retained')
  await button(page, '查看证据').first().click()
  await expect(page.getByRole('dialog').getByRole('table')).toContainText('乙')
  await page.keyboard.press('Escape')
  review = true
  await button(page, '重新查询').click()
  await expect(page.getByText('待复核', { exact: true })).toBeVisible()
  await button(page, '查看证据').first().click()
  await expect(page.getByRole('dialog')).toContainText('缺失数 3')
  await expect(page.getByRole('dialog')).toContainText('0、b-7、unknown')
  await expect(page.getByRole('dialog').getByRole('table')).toHaveCount(0)
  await button(page, '关闭证据详情').click()
  await button(page, '执行过程').click()
  await expect(page.locator('main')).toContainText('请确认原件')
  await expect(page.locator('main')).not.toContainText(/内部|禁止显示|其他文件/)
  api.verify()
})

test('状态轮询期间查看执行阶段，失败时展示后端原因并且没有验证成功标记', async ({ page }) => {
  let reads = 0
  let finish!: () => void
  const gate = new Promise<void>(resolve => { finish = resolve })
  const api = await backend(page, async (r, path) => {
    if (path.endsWith('/result')) return r.fulfill({ json: {
      status: 'failed', verification: { passed: false, reason: '映射丢失' },
      execution: { steps: [{ title: '核对样本', status: 'failed', failure_reason: '标识缺失', input_summary: '隐藏参数' }] },
      metrics: { mae: 12.456 }, issues: [{ title: '不显示的问题' }],
    } })
    if (++reads === 1) return r.fulfill({ json: { status: 'running', stage: '检查输入', execution_steps: [{ title: '读取样本', status: 'running' }] } })
    await gate
    return r.fulfill({ json: { status: 'done' } })
  })
  await recover(page, 'progress-j')
  await page.getByRole('link', { name: '查看执行过程' }).click()
  try {
    await expect(page.getByText(/当前阶段.*检查输入/)).toBeVisible()
    await expect(page.getByText('执行中', { exact: true })).toBeVisible()
  } finally { finish() }
  await expect(page.getByText('标识缺失', { exact: true })).toBeVisible()
  await expect(page.locator('main')).toContainText('映射丢失')
  await expect(page.locator('main')).not.toContainText(/隐藏参数|12\.456|不显示的问题|验证通过|读取样本/)
  api.verify()
})

test('没有日志时不补写规划或验证，窄屏检查证据和统计回退', async ({ page }) => {
  const api = await backend(page, async (r, path) => r.fulfill({ json: path.endsWith('/result')
    ? { diagnosis: fixture.diagnosis, trace: '私有实录' } : { status: 'succeeded' } }))
  await openResult(page, 'no-log')
  await page.setViewportSize({ width: 360, height: 780 })
  await button(page, '查看证据').first().click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('缺失数 3')
  await expect(dialog).toContainText('未返回对应记录')
  expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
  await button(page, '关闭证据详情').click()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await button(page, '执行过程').click()
  await expect(page.locator('main')).toContainText('后端尚未返回')
  await expect(page.locator('main')).not.toContainText(/私有实录|验证通过|本地规则演示/)
  api.verify()
})

test('离线样例同时定位重复行和首次出现行，时间线标明本地规则', async ({ page }) => {
  await page.goto('/diagnosis')
  await page.getByLabel('筛选严重程度').selectOption('中')
  await button(page, '查看证据').click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('orders.json')
  await expect(dialog).toContainText('已定位 2 / 2 条')
  await expect(dialog.getByRole('row')).toHaveCount(3)
  await expect(dialog.locator('.highlight')).toHaveText(['OD-1002', 'OD-1002'])
  await page.keyboard.press('Escape')
  await button(page, '执行过程').click()
  await expect(page.locator('main')).toContainText('未调用在线模型')
  await page.locator('summary').filter({ hasText: '标记异常' }).click()
  await expect(page.getByText(/标记 2 行疑似异常/)).toBeVisible()
})

test('多来源缺少文件名时不猜测，单纯完成验证步骤不代表通过', async ({ page }) => {
  const api = await backend(page, async (r, path) => r.fulfill({ json: path.endsWith('/result') ? {
    issues: [{ type: '重复', evidence: [
      { file: 'one.csv', field: 'code', row_id: '001' },
      { file: 'two.csv', field: 'code', row_id: '001' },
    ] }],
    preview: [{ row_id: '001', code: '来源不确定' }],
    timeline: [
      { kind: 'plan', title: '准备去重', status: 'success' },
      { kind: 'tool', title: '检查标识', tool: 'check_keys', duration_ms: 28 },
      { kind: 'verification', title: '核对行数', status: 'completed' },
    ],
  } : { status: 'completed' } }))
  await openResult(page, 'shared-id')
  await button(page, '查看证据').click()
  const panel = page.getByRole('dialog')
  await expect(panel).toContainText('one.csv')
  await expect(panel).toContainText('two.csv')
  await expect(panel).not.toContainText('来源不确定')
  await expect(panel.getByRole('table')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await button(page, '执行过程').click()
  await expect(page.getByRole('region', { name: '模型规划' })).toContainText('准备去重')
  await expect(page.getByRole('region', { name: '实际执行' })).toContainText('状态未提供')
  const verification = page.getByRole('region', { name: '结果验证' })
  await expect(verification).toContainText('核对行数')
  await expect(verification).not.toContainText('验证通过')
  api.verify()
})

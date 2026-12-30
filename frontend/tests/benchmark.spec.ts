import { expect, test, type Page } from '@playwright/test'
import { compare, parseBatch, summarize, threshold } from '../src/utils/benchmark'
import { backend, button, link, recover } from './backend-fixtures'
import { hintLevels } from '../src/types/benchmark'

function baselineFile() {
  // Two synthetic cases on different platforms with asymmetric decisions.
  const newCounts = (success: number, partially: number, failed: number) =>
    ({ success, partially, failed, total: success + partially + failed })
  const one = newCounts(1, 0, 0), partial = newCounts(0, 1, 0), failed = newCounts(0, 0, 1)
  return {
    stamp: 'baseline-test', generated_at: '2026-12-30', test_stamp: 'fixture', judge_model: 'test-judge',
    test_model_id: 'test-model', total_units: 8, completed_units: 8, expected_units: 8, missing_units: 0,
    overall: { ...newCounts(4, 1, 3), strict_success_rate: 0.5, success_rate_incl_partial: 0.625 },
    by_hint: { '-1': newCounts(0, 0, 2), '0': newCounts(1, 1, 0), '1': newCounts(1, 0, 1), '2': newCounts(2, 0, 0) },
    by_platform: { Alpha: newCounts(1, 1, 2), Beta: newCounts(3, 0, 1) },
    by_platform_hint: {
      Alpha: { '-1': failed, '0': partial, '1': failed, '2': one },
      Beta: { '-1': failed, '0': one, '1': one, '2': one },
    },
    by_case: {
      'Q-01': { platform: 'Alpha', hints: { '-1': 'failed', '0': 'partially', '1': 'failed', '2': 'success' },
        reference_answer: 'PRIVATE_REFERENCE', prompt: 'PRIVATE_PROMPT' },
      'Q-02': { platform: 'Beta', hints: { '-1': 'failed', '0': 'success', '1': 'success', '2': 'success' } },
    },
    judge_usage: { raw: 'PRIVATE_USAGE' }, cost_estimate: 'PRIVATE_COST',
  }
}

test('B 汇总的一案四档是四条裁决，缺少改进版时没有配对、分数或运行状态', () => {
  const parsed = parseBatch(baselineFile())
  expect(parsed.baseline?.rows).toHaveLength(2)
  expect(parsed.cases).toHaveLength(8)
  expect(parsed.cases.slice(0, 4).map(c => c.level)).toEqual(hintLevels)
  expect(parsed.cases.every(c => c.version === 'baseline' && c.score == null && !c.runtime && !c.verification)).toBe(true)
  expect(summarize(parsed, 'baseline')).toMatchObject({ total: 8, evaluated: 8, live: 0,
    counts: { success: 4, partially: 1, failed: 3 } })
  expect(compare(parsed).pairs).toEqual([])
  expect(JSON.stringify(parsed)).not.toContain('PRIVATE_')
})

test('B 汇总逐级核对交叉表、分母及比例，损坏批次不能降级为零分', () => {
  const raw = baselineFile()
  for (const field of ['by_hint', 'by_case', 'by_platform', 'by_platform_hint', 'overall'] as const) {
    expect(() => parseBatch({ ...raw, [field]: {} })).toThrow()
  }
  const invalid = [
    { total_units: 7 }, { completed_units: 7 }, { expected_units: 9 }, { missing_units: 1 }, { cases: [] },
    { overall: { ...raw.overall, strict_success_rate: 0.4 } },
    { by_hint: { ...raw.by_hint, '0': raw.by_hint['1'] } },
    { by_platform: { ...raw.by_platform, Beta: raw.by_platform.Alpha } },
    { by_platform_hint: { ...raw.by_platform_hint, Alpha: raw.by_platform_hint.Beta } },
    { by_case: { ...raw.by_case, ' Q-01': raw.by_case['Q-01'] } },
  ]
  for (const change of invalid) expect(() => parseBatch({ ...raw, ...change })).toThrow()
  for (const value of ['skipped', 'unknown', 'pending', ''] as const) {
    const data = baselineFile()
    data.by_case['Q-01'].hints['1'] = value
    expect(() => parseBatch(data)).toThrow(/裁决/)
  }
  const { hints } = raw.by_case['Q-01']
  expect(() => parseBatch({ ...raw, by_case: { a: { platform: 'Alpha', hints: { ...hints, '3': 'failed' } } } })).toThrow()
})

const config = { id: 'v1', evaluator: 'example', seed: 2 }
const base = { case_id: 'QA-001', prompt_level: 0, version: 'baseline', run_source: 'live',
  task_id: 'qa-job', run_status: 'completed', verification_status: 'passed', issue: '金额为空', row_id: ['a', 'b'],
  evidence: { source_lines: [4, 5], row_id: ['a', 'b'] }, description: '核对两行', score: 0, status: 'failed',
  reason: '缺少证据', m1: 0, m2: 0, m3: 0 }
const improved = { ...base, version: 'improved', score: 0.85, status: 'success', m1: 1, m2: 0, m3: 1 }
const batch = (cases: unknown[]) => ({ batch_id: 'QA', evaluated_at: '2026-12-27', config, cases })
const open = async (page: Page) => {
  await link(page, '实验评测').click()
  await button(page, '智能体基准评测').click()
  await expect(page.getByText('暂无评测批次')).toBeVisible()
}
async function load(page: Page, data: unknown) {
  await page.locator('.bench input[type=file]').setInputFiles({ name: 'benchmark_summary.json',
    mimeType: 'application/json', buffer: Buffer.from(typeof data === 'string' ? data : JSON.stringify(data)) })
}

test('B 汇总与配对批次切换，按平台、提示等级、裁决联动筛选，移动端保留完整分母', async ({ page }) => {
  const api = await backend(page)
  await open(page)
  const raw = baselineFile()
  await load(page, { batches: [raw, batch([base, improved]), raw] })
  const panel = page.getByRole('region', { name: '基线评测' })
  const bench = page.locator('.bench')
  await expect(bench).toContainText('自动评审模型 test-judge')
  await expect(bench).toContainText('测试模型 test-model')
  await expect(panel.locator('dd')).toHaveText(['2', '8', '50.00%', '62.50%'])
  await expect(panel).toContainText('4 / 8 条')
  await expect(panel).toContainText('5 / 8 条')
  await expect(bench).not.toContainText(/PRIVATE_|真实运行|维度均分|得分对比|提升幅度/)
  const matrix = panel.getByRole('table', { name: '基线案例明细' })
  await expect(matrix.locator('tbody tr')).toHaveCount(2)
  await expect(matrix.locator('tbody tr').first().locator('td')).toHaveText(['Alpha', '失败', '部分成功', '失败', '成功'])
  await panel.getByLabel('筛选提示等级').selectOption('0')
  await panel.getByLabel('筛选评测结果').selectOption('partially')
  await expect(panel).toContainText('匹配 1 个案例 · 1 条裁决')
  await expect(matrix.locator('tbody tr')).toHaveCount(1)
  await panel.getByLabel('筛选数据平台').selectOption('Beta')
  await expect(panel).toContainText('没有符合条件的案例')
  await page.getByLabel('选择评测批次').selectOption('2')
  await expect(panel).toContainText('匹配 2 个案例 · 8 条裁决')
  await panel.getByLabel('搜索评测案例').fill('q-02')
  await expect(matrix.locator('tbody tr')).toHaveCount(1)
  await panel.getByText('重置筛选').click()
  await page.setViewportSize({ width: 360, height: 800 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await expect(matrix.locator('tbody tr')).toHaveCount(2)
  await page.getByLabel('选择评测批次').selectOption('1')
  await expect(panel).toHaveCount(0)
  await expect(bench).toContainText('QA-001')
  await load(page, { ...raw, total_units: 9 })
  await expect(bench.getByRole('alert')).toContainText('完成数')
  await expect(bench).not.toContainText(/QA-001|Q-01/)
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toMatch(/Q-01|test-judge|PRIVATE_/)
  expect(api.calls.every(c => c.startsWith('GET '))).toBe(true)
  api.verify()
})

test('评分区间边界和权重只校验，不覆盖原判或补全缺失值', () => {
  expect([0, 0.449999, 0.45, 0.849999, 0.85, 1].map(threshold)).toEqual(
    ['failed', 'failed', 'partially', 'partially', 'success', 'success'])
  const data = parseBatch(batch([improved, { ...base, score: 0.85 }, { ...base, score: undefined, status: undefined }]))
  expect(data.cases[0].warnings).toEqual([])
  expect(data.cases[1].warnings).toHaveLength(2)
  expect(data.cases[1]).toMatchObject({ verdict: 'failed', score: 0.85 })
  expect(data.cases[2].score).toBeUndefined()
  expect(data.cases[2].verdict).toBe('pending')
})

test('同一基线案例保留两次失败评审，重放去重，不推断最终判定', () => {
  const first = { review_id: 'a', score: 0, status: 'failed' }
  const second = { review_id: 'b', score: 0.125, status: 'failed' }
  const data = parseBatch(batch([{ case_id: 'local', version: 'baseline', reviews: [first, second, first] }]))
  expect(data.cases[0].reviews.map(r => r.score)).toEqual([0, 0.125])
  expect(data.cases[0].reviews.map(r => r.verdict)).toEqual(['failed', 'failed'])
  expect(data.cases[0].score).toBeUndefined()
  expect(data.cases[0].warnings).toHaveLength(1)
  expect(summarize(data, 'baseline')).toMatchObject({ total: 1, evaluated: 1, counts: { failed: 0, pending: 1 } })
  const conflict = parseBatch(batch([{ ...base, reviews: [first, { ...second, review_id: 'a' }] }])).cases[0]
  expect(conflict.reviews).toHaveLength(2)
  expect(conflict.warnings[0]).toContain('冲突')
})

test('缺失、非法、重复、错级、错配置与跨来源数据不进入配对改善统计', () => {
  const rows = [base, { ...improved, config: { seed: 2, evaluator: 'example', id: 'v1' } }]
  for (const [i, override] of [{ prompt_level: 1 }, { config: { ...config, seed: 3 } }, { score: '0' },
    { status: 'skipped' }, { prompt_level: undefined }, { run_source: 'mock' }, { config: null }, { score: 1.1 }].entries()) {
    rows.push({ ...base, case_id: 'id' + i }, { ...improved, case_id: 'id' + i, ...override } as typeof base)
  }
  const data = parseBatch(batch([...rows, { ...base, case_id: 'dup' }, { ...base, case_id: 'dup' },
    { ...improved, case_id: 'dup' }, {}, null, { ...base, case_id: '' }]))
  expect(data.rejected).toBe(3)
  expect(summarize(data, 'baseline').excluded).toBe(2)
  const result = compare(data)
  expect(result.pairs.map(p => p.delta)).toEqual([0.85])
  expect(result.unpaired).toHaveLength(19)
  expect(result.means.map(m => [m.count, m.baseline, m.improved])).toEqual([[1, 0, 1], [1, 0, 0], [1, 0, 1]])
  expect(compare(parseBatch({ cases: [base, improved] })).pairs).toHaveLength(0)
})

test('分布按版本统计，跳过与待评不计参评，回放和模拟不计真实运行，维度按共同有效值取均值', () => {
  const data = parseBatch(batch([base, { ...improved, m3: null },
    { ...base, case_id: 'q', run_source: 'mock', status: 'skipped', score: null },
    { ...base, case_id: 'r', run_source: 'replay', status: undefined, score: null }]))
  expect(summarize(data, 'baseline')).toEqual({ total: 3, evaluated: 1, excluded: 0, live: 1,
    counts: { failed: 1, skipped: 1, pending: 1, success: 0, partially: 0 } })
  expect(compare(data).means[2]).toMatchObject({ count: 0, baseline: undefined, improved: undefined })
})

test('无治理任务时只读加载，批次切换和错误清空旧结果，样例、网络及存储隔离', async ({ page }) => {
  const api = await backend(page)
  await open(page)
  const first = { ...base, prompt: 'PRIVATE_Q', reference_answer: 'PRIVATE_A',
    evidence: { ...base.evidence, reference_answer: 'PRIVATE_E' }, reviews: [{ score: 0, status: 'failed', raw: 'PRIVATE_R' }] }
  const data = { ...batch([first, improved]), config: { ...config, secret: 'PRIVATE_KEY' } }
  expect(JSON.stringify(parseBatch(data))).not.toContain('PRIVATE_')
  await load(page, { batches: [data, { batch_id: 'empty', cases: [] }] })
  await expect(page.getByRole('img', { name: /^版本得分对比 · QA-001 0 0.85 \+0.85/ }).locator('svg')).toBeVisible()
  await expect(page.getByRole('img', { name: /^维度均分对比 · m1 0 1 1 对/ })).toBeVisible()
  await button(page, '基线').click()
  await expect(page.getByRole('img', { name: /^评测结果分布 · 成功 0，部分成功 0，失败 1/ })).toBeVisible()
  await button(page, '查看详情').first().click()
  const dialog = page.getByRole('dialog')
  for (const text of ['qa-job', 'a、b', 'source_lines · 4、5', '核对两行', '缺少证据', 'completed', 'passed', 'failed']) {
    await expect(dialog).toContainText(text)
  }
  await expect(page.locator('body')).not.toContainText('PRIVATE_')
  await page.keyboard.press('Escape')
  await page.getByLabel('选择评测批次').selectOption('1')
  await expect(page.getByText('该批次暂无有效案例')).toBeVisible()
  await expect(page.locator('.bench')).not.toContainText('QA-001')
  await button(page, '查看合成样例').click()
  await expect(page.locator('.bench')).toContainText('SAMPLE-01')
  await button(page, '返回本地批次').click()
  await expect(page.locator('.bench')).not.toContainText('SAMPLE-01')
  await page.getByLabel('选择评测批次').selectOption('0')
  await load(page, '{')
  await expect(page.getByRole('alert')).toContainText('读取失败')
  await expect(page.locator('.bench')).not.toContainText('QA-001')
  await load(page, batch([base]))
  await expect(page.locator('.bench')).toContainText('QA-001')
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toMatch(/PRIVATE_|QA-001/)
  await page.reload()
  await button(page, '智能体基准评测').click()
  await expect(page.getByText('暂无评测批次')).toBeVisible()
  expect(api.calls.every(c => /^GET (\/health|\/api\/(models|cases))$/.test(c))).toBe(true)
  api.verify()
})

test('评测失败、跳过和任务状态相互独立，切换页面保留批次，支持分页与筛选', async ({ page }) => {
  const api = await backend(page, route => route.fulfill({ json: { task_id: 'qa-job', status: 'completed',
    result: { verification: { status: 'passed' }, evaluator: { status: 'failed' }, metrics: { mae: 0.1 } } } }))
  await recover(page, 'qa-job')
  await expect(page.getByText('任务完成', { exact: true })).toBeVisible()
  await open(page)
  const paired = Array.from({ length: 7 }, (_, i) => [base, improved].map(c => ({ ...c, case_id: 'pair-' + i }))).flat()
  await load(page, batch([...paired, { ...base, status: 'skipped', score: null }]))
  await button(page, '下组').click()
  await expect(page.getByRole('img', { name: /^版本得分对比 · pair-5/ })).toBeVisible()
  await button(page, '下一页').click()
  const table = page.getByRole('table', { name: '评测案例' })
  await expect(table).toContainText('pair-3')
  await page.getByLabel('搜索评测案例').fill('pair-0')
  await page.getByLabel('筛选评测结果').selectOption('failed')
  await expect(table.locator('tbody tr')).toHaveCount(1)
  await button(page, '重置筛选').click()
  await button(page, '未配对 1').click()
  await expect(table).toContainText('QA-001')
  await expect(table).toContainText('跳过')
  await button(page, '当前任务评测').click()
  await expect(page.locator('main')).toContainText('任务完成')
  await link(page, '数据画像').click()
  await link(page, '实验评测').click()
  await button(page, '智能体基准评测').click()
  await expect(page.locator('.bench')).toContainText('批次 QA')
  await button(page, '清空批次').click()
  await expect(page.getByText('暂无评测批次')).toBeVisible()
  api.verify()
})

test('手机宽度合成样例、长标识、图表、抽屉和未配对列表不溢出', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 })
  await page.goto('/evaluation?tab=benchmark')
  await button(page, '查看合成样例').click()
  await expect(page.locator('.bench .visual svg')).toHaveCount(3)
  const width = () => page.evaluate(() => document.documentElement.scrollWidth)
  expect(await width()).toBe(360)
  const id = 'long-case-name'.repeat(16)
  await load(page, batch([{ ...base, case_id: id, issue: id }]))
  await button(page, '未配对 1').click()
  await expect(page.getByRole('table', { name: '评测案例' })).toContainText(id)
  expect(await width()).toBe(360)
  await button(page, '查看详情').click()
  await expect(page.getByRole('dialog')).toContainText(id)
  expect(await page.getByRole('dialog').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
  await button(page, '关闭案例详情').click()
})

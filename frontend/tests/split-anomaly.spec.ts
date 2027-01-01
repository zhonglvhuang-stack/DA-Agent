import { expect, test } from '@playwright/test'
import { backend, button, link, recover } from './backend-fixtures'
import { reviewCounts, reviewPlan } from '../src/utils/reviewCounts'
import { groundTruth, taskLayers } from '../src/utils/taskResults'
import { matchesTaskDetails } from '../src/utils/detailSource'

const summary = {
  total_rows: 4, anomaly_count: 1, statistical_review_count: 1, anomaly_rate: 0.25,
  missing_rows: 3, missing_cells: 4, missing_only_count: 1,
  missing_and_anomaly_count: 1, missing_and_review_count: 1, unflagged_count: 1,
}
const result = {
  status: 'succeeded', verified: true, summary,
  predictions: [
    { row_id: '01', predicted_label: 0, score: 0.6 },
    { row_id: 1, predicted_label: 0, score: 0.1 },
    { row_id: 3016, predicted_label: 1, score: 1.3 },
    { row_id: 0, predicted_label: 0, score: 0 },
  ],
  anomalies: [{ row_id: 3016, column: 'ph', actual_value: 0, score: 1.3, priority: 'high',
    anomaly_type: 'iqr', additional_evidence: [{ column: 'Hardness', anomaly_type: 'mad', actual_value: 0 }] }],
  review_candidates: [{ row_id: '01', column: 'Hardness', actual_value: 400, anomaly_type: 'mad' }],
  missing_values: [{ row_id: 0, column: 'ph' }, { row_id: 3016, column: 'Sulfate' },
    { row_id: '01', column: 'ph' }, { row_id: 0, column: 'Sulfate' }],
}
const profile = { file: 'water.jsonl', rows: 4 }

test('逐条比对任务、案例、数据集及工作表，兼容缺省来源和首表 0', () => {
  const book = { id: 'workbook', caseId: '', datasetId: 'book', sheetIndex: 0 }
  const source = { task_id: book.id, case_id: null, dataset_id: 'book', sheet_index: 0 }
  const first = result.missing_values[0]!
  const missing = (fields: object) => ({ ...result, missing_values: [{ ...first, ...fields }, ...result.missing_values.slice(1)] })
  expect(reviewPlan(result, profile, book)?.counts.high).toBe(1)
  expect(reviewPlan(missing(source), profile, book)?.counts.high).toBe(1)
  for (const fields of [{ task_id: 'another' }, { case_id: 'demo_01' }, { dataset_id: 'other' },
    { sheet_index: 1 }, { sheet_index: '0' }, { sheet_index: false }, { task_id: '' }]) {
    expect(reviewPlan(missing(fields), profile, book)).toBeNull()
  }
  const foreign = { task_id: 'another' }
  expect(reviewPlan({ ...missing(foreign), task_id: 'workbook' }, profile)).toBeNull()
  for (const key of ['predictions','anomalies','review_candidates','missing_values','issues','review_rows','imputed_cells']) {
    expect(matchesTaskDetails([{ [key]: [source, foreign] }], book)).toBe(false)
    expect(matchesTaskDetails([{ experiments: { [key]: [{ ...source, additional_evidence: [foreign] }] } }], book)).toBe(false)
  }
  expect(matchesTaskDetails([{ profile: { sheet_index: 0 } }], { ...book, sheetIndex: 1 })).toBe(false)
  expect(matchesTaskDetails([{ profile: { sheet_index: 0 } }], { id: book.id, caseId: 'demo_01' })).toBe(false)
  expect(matchesTaskDetails([{ issues: [{ evidence: { case_id: 'other' } }] }], { id: book.id, caseId: 'demo_01' })).toBe(false)
  expect(matchesTaskDetails([{ issues: [{ evidence: [{ locations: [foreign] }] }] }], book)).toBe(false)
  const run = { row_ids: [1], before: [null], after: [2] }
  expect(matchesTaskDetails([{ completion: { runs: [run] } }], book)).toBe(true)
  expect(matchesTaskDetails([{ completion: { runs: [{ ...run, ...foreign }] } }], book)).toBe(false)
  expect(matchesTaskDetails([{ experiment: { imputation: [{ runs: [{ cells: [foreign] }] }] } }], book)).toBe(false)
  expect(matchesTaskDetails([{ predictions: [{ id: 'business-id', row_id: 0, values: foreign }],
    original_rows: [foreign], preview: [foreign], rows: [foreign] }], book)).toBe(true)
})

test('旧版 issues 补充证据同样校验来源，未分级的旧记录仍可读取', () => {
  const job = { id: 'old', caseId: 'demo_01' }
  const old = { status: 'succeeded', verified: true, summary: { total_rows: 1, alert_count: 1, review_count: 1 },
    predictions: [result.predictions[2]], issues: [{ row_id: 3016, priority: 'high' }] }
  expect(reviewPlan(old, undefined, job)?.counts.high).toBe(1)
  expect(reviewPlan({ ...old, issues: [{ ...old.issues[0], additional_evidence: [{ task_id: 'foreign' }] }] },
    undefined, job)).toBeNull()
  expect(reviewPlan({ ...old, summary: { total_rows: 1, alert_count: 1 } }, undefined, job)).toBeUndefined()
  expect(matchesTaskDetails([{ issues: [{ row_id: 'old', case_id: 'demo_01' }] }], job)).toBe(true)
  expect(matchesTaskDetails([{ issues: [{ dataset_id: 'other' }] }], job)).toBe(false)
})

test('来源冲突的缺失明细不能显示、入库或下载，修正后原任务可以重新查询', async ({ page }) => {
  const task_id = 'detail-source'
  const bad = { ...result, missing_values: result.missing_values.map((cell, i) =>
    i === 1 ? { ...cell, task_id: 'foreign' } : cell) }
  let fixed = false
  const files: string[] = []
  page.on('download', file => files.push(file.suggestedFilename()))
  const api = await backend(page, async (route, path) => {
    const report = path.endsWith('/report')
    const data = { task_id, status: 'succeeded', request: { case_id: 'demo_01', mode: 'anomaly' }, profile,
      result: fixed && !report ? result : bad }
    if (route.request().url().endsWith('format=md')) {
      return route.fulfill({ contentType: 'text/markdown', body: '# 任务\n~~~json\n' + JSON.stringify(data) + '\n~~~' })
    }
    return route.fulfill({ json: report ? [data] : path.endsWith('/result') ? data : { task_id, status: 'succeeded' } })
  })
  await recover(page, task_id)
  await expect(page.getByText(/结果明细与当前任务.*来源不一致/).first()).toBeVisible()
  await expect(page.getByRole('link', { name: '查看任务结果' })).toHaveCount(0)
  await button(page, '历史结果').click()
  await expect(page.locator('.history-dialog')).toContainText('暂无已保存结果')
  await button(page, '关闭历史结果').click()
  fixed = true
  await recover(page, task_id)
  await expect(page.getByText('已保存到历史结果', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: '查看报告' }).click()
  for (const name of ['下载 JSON', '预览 Markdown', '下载 Markdown']) {
    await button(page, name).click()
    await expect(page.getByRole('alert')).toContainText('来源不一致')
    await expect(page.locator('main pre')).toHaveCount(0)
  }
  expect(files).toEqual([])
  api.verify()
})

test('流式旧版样例携带其他任务来源时回退到同一任务的结果查询', async ({ page }) => {
  const task_id = 'stream-source'
  const frames = [
    { event: 'message.start', stage: 'verification', message_id: 'v' },
    { event: 'message.data', stage: 'verification', message_id: 'v', data: { passed: true,
      review_rows: [{ task_id: 'foreign', row_id: 'WRONG-ROW', priority: 'high' }] } },
    { event: 'message.end', stage: 'verification', message_id: 'v', status: 'completed' },
    { event: 'task.end', status: 'succeeded' },
  ].map((e,i) => 'id: ' + (i+1) + '\nevent: ' + e.event + '\ndata: ' +
    JSON.stringify({ ...e, event_id: i+1, task_id, round: 1 }) + '\n\n').join('')
  const api = await backend(page, async (route, path) => {
    if (path.endsWith('/stream')) return route.fulfill({ contentType: 'text/event-stream', body: frames })
    return route.fulfill({ json: path.endsWith('/result') ? { task_id, status: 'succeeded', profile, result }
      : { task_id, status: 'succeeded' } })
  }, true)
  await recover(page, task_id)
  await expect(page.getByRole('link', { name: '查看异常明细' })).toBeVisible()
  expect(api.calls).toContain('GET /api/tasks/' + task_id)
  expect(api.calls.filter(c => c === 'POST /api/tasks')).toHaveLength(0)
  await expect(page.locator('[data-stage=verification]')).toHaveCount(0)
  api.verify()
})

test('原生 D 没有 source 时也要核对标签列、验证范围和完整分组', () => {
  const last = { tool: 'run_anomaly', status: 'verified', params: { label_column: 'flag' },
    verification: { passed: true, checks: { metric_scope: true } } }
  const task = { source: 'upload', status: 'succeeded', profile, executions: [last],
    request: { dataset_id: 'sample', mode: 'anomaly', params: { label_column: 'flag' } },
    result: { ...result, metrics: { f1: 1 } } }
  expect(groundTruth(taskLayers(task))).toBe(true)
  expect(groundTruth(taskLayers({ ...task, result: { ...task.result, missing_values: [] } }))).toBeUndefined()
  expect(groundTruth(taskLayers({ ...task, has_ground_truth: false }))).toBe(false)
  last.params.label_column = 'other'
  expect(groundTruth(taskLayers(task))).toBeUndefined()
  last.params.label_column = 'flag'
  last.verification.checks.metric_scope = false
  expect(groundTruth(taskLayers(task))).toBeUndefined()
})

test('新版 D 按行去重、按单元格计缺失，精简摘要可从完整清单恢复', () => {
  const plan = reviewPlan(result, profile)!
  expect(plan.counts).toEqual({ total: 4, high: 1, ordinary: 1, review: 3,
    split: { missingOnly: 1, missingRows: 3, missingCells: 4, missingHigh: 1, missingOrdinary: 1, unflagged: 1 } })
  expect(reviewCounts(summary)).toEqual(plan.counts)
  expect(reviewPlan({ ...result, source: 'D', summary: {
    total_rows: 4, anomaly_count: 1, statistical_review_count: 1,
  } })?.counts).toEqual(plan.counts)
  expect(plan.priorities.get('01')).toBe('review')
  expect(plan.priorities.has('1')).toBe(false)
  expect([...plan.missing!.get('0')!]).toEqual(['ph', 'Sulfate'])
  const zero = { status: 'succeeded', verified: true, anomalies: [], review_candidates: [], missing_values: [],
    predictions: [result.predictions[1]], summary: { total_rows: 1, anomaly_count: 0, statistical_review_count: 0 } }
  expect(reviewPlan(zero)?.counts.split?.unflagged).toBe(1)
})

test('新版 D 拒绝错误关联和不完整分组，不能退回旧数组显示部分结果', () => {
  expect(reviewPlan(result, { rows: 5 })).toBeNull()
  const first = result.anomalies[0]!
  for (const invalid of [
    { verified: false }, { missing_values: undefined }, { review_candidates: [] },
    { anomalies: [{ ...first, score: 0.5 }] }, { anomalies: [{ ...first, row_id: 0 }] },
    { anomalies: [{ ...first, additional_evidence: [{ row_id: 1 }] }] },
    { review_candidates: [{ row_id: '01', file: 'other.csv' }] },
    { missing_values: [...result.missing_values, result.missing_values[0]] },
    { missing_values: [{ row_id: 4, column: 'ph' }, ...result.missing_values.slice(1)] },
    { summary: { ...summary, missing_and_anomaly_count: 0 } }, { summary: { ...summary, anomaly_rate: 0.75 } },
    { summary: { ...summary, review_count: 2 } }, { summary: { ...summary, alert_count: 2 } },
  ]) {
    const bad = { ...result, ...invalid }
    expect(reviewPlan(bad, profile)).toBeNull()
  }
})

test('新版分组冲突时隐藏旧数组、统计和明细', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result')
    ? { status: 'succeeded', profile, anomalies: result.anomalies, result: { ...result, review_candidates: [] } }
    : { status: 'succeeded' } }))
  await recover(page, 'split-mismatch')
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await button(page, '异常数据').click()
  const panel = page.getByRole('region', { name: '算法检测结果' })
  await expect(panel).toContainText('已隐藏分级统计')
  await expect(panel.getByRole('table', { name: '异常数据明细' })).toHaveCount(0)
  api.verify()
})

test('新版流式核查只认已验证的三份清单，阻止不一致的报告下载', async ({ page }) => {
  const task_id = 'split-flow'
  const frames = [
    { event: 'message.start', stage: 'execution', message_id: 'e' },
    { event: 'message.data', stage: 'execution', message_id: 'e', data: { tool: 'run_anomaly', summary } },
    { event: 'message.end', stage: 'execution', message_id: 'e', status: 'completed' },
    { event: 'message.start', stage: 'verification', message_id: 'v' },
    { event: 'message.data', stage: 'verification', message_id: 'v',
      data: { passed: true, review_rows: [{ row_id: 'wrong', priority: 'high' }] } },
    { event: 'message.end', stage: 'verification', message_id: 'v', status: 'completed' },
    { event: 'message.start', stage: 'report', message_id: 'r' },
    { event: 'message.data', stage: 'report', message_id: 'r',
      data: { kind: 'report', downloads: { json: '/api/tasks/split-flow/report?format=json' } } },
    { event: 'message.end', stage: 'report', message_id: 'r', status: 'completed' },
    { event: 'task.end', status: 'succeeded' },
  ].map((e, i) => 'id: ' + (i+1) + '\nevent: ' + e.event + '\ndata: ' +
    JSON.stringify({ ...e, event_id: i+1, task_id, round: 1 }) + '\n\n').join('')
  let invalid = false
  const api = await backend(page, async (route, path) => {
    if (path.endsWith('/stream')) return route.fulfill({ contentType: 'text/event-stream', body: frames })
    return route.fulfill({ json: { task_id, status: 'succeeded', profile,
      result: path.endsWith('/report') && invalid ? { ...result, missing_values: [] } : result } })
  }, true)
  await recover(page, task_id)
  await expect(page.locator('[data-stage=execution]')).toContainText('预测异常 1 行，普通复核 1 行，仅缺失 1 行')
  const rows = page.getByRole('table', { name: '待核查记录示例' }).locator('tbody tr')
  await expect(rows).toHaveCount(3)
  await expect(rows.first().locator('td')).toHaveText(['3016','预测异常','ph','iqr','1.3','Sulfate'])
  await expect(rows.last()).toContainText('仅缺失')
  const download = page.waitForEvent('download')
  await button(page, '下载 JSON').click()
  await download
  invalid = true
  await button(page, '下载 JSON').click()
  await expect(page.getByRole('alert')).toContainText('异常分组与预测或缺失明细不一致')
  api.verify()
})

test('新版异常图表、行明细、实验和历史回看按同一行关联零值与缺失', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result')
    ? { status: 'succeeded', profile, result } : { status: 'succeeded' } }))
  await recover(page, 'split-table')
  await expect(page.locator('.flow .breakdown b')).toHaveText(['4', '1', '1', '1', '1'])
  await page.getByRole('link', { name: '查看异常明细' }).click()
  const panel = page.getByRole('region', { name: '算法检测结果' })
  await expect(panel.getByLabel('异常数据概览').locator('b')).toHaveText(['4', '1', '1', '1', '1'])
  await expect(panel).toContainText('4 个缺失单元格，涉及 3 行')
  const scope = panel.getByLabel('记录范围')
  const rows = panel.getByRole('table', { name: '异常数据明细' }).locator('tbody tr')
  await expect(scope).toHaveValue('high')
  await expect(rows).toHaveCount(1)
  await expect(rows).toContainText('row_id 3016')
  await expect(rows).toContainText('缺失 Sulfate')
  await expect(rows.locator('td').nth(2)).toHaveText('0')
  await rows.getByText('查看详情').click()
  await expect(panel.getByRole('dialog')).toContainText('补充依据 · Hardness · MAD 离群 · 实际值 0')
  await page.keyboard.press('Escape')
  await scope.selectOption('ordinary')
  await expect(rows).toContainText('row_id 01')
  await scope.selectOption('onlyMissing')
  await expect(rows).toHaveCount(1)
  await expect(rows).toContainText('缺失 ph、Sulfate')
  await scope.selectOption('unflagged')
  await expect(rows).toContainText('row_id 1')
  await scope.selectOption('missing')
  await expect(rows).toHaveCount(3)
  await panel.getByLabel('异常字段').selectOption('ph')
  await expect(rows).toHaveCount(3)
  await scope.selectOption('detected')
  await expect(rows).toHaveCount(1)
  await link(page, '算法实验').click()
  await expect(page.getByRole('img', { name: /^异常检测散点图/ })).toHaveAccessibleName(/row_id 01.*普通复核.*row_id 3016.*预测异常.*仅缺失/)
  await button(page, '历史结果').click()
  const history = page.locator('.history-dialog')
  await expect(history.locator('.info')).toContainText('共 4 行，预测异常 1 行，普通复核 1 行，仅缺失 1 行，未标记 1 行')
  await history.locator('.open').click()
  await expect(history.getByLabel('异常数据概览').locator('b')).toHaveText(['4', '1', '1', '1', '1'])
  api.verify()
})

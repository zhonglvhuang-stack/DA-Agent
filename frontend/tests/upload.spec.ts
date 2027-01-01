import { expect, test, type Page } from '@playwright/test'
import { backend, button, submit } from './backend-fixtures'
import { sampleWarnings } from '../src/utils/dcaSamples'
import { backendDiagnosis } from '../src/utils/backendDiagnosis'

test('上传规则不把行索引、标识、跨文件或含无效值的证据转换为物理行号', () => {
  const item = { file: 'test.csv', issue: 'type_or_format_error', rule: 'invalid_date', evidence: [7] }
  const issues = [item, { ...item, source_lines: [11], evidence: undefined }, { ...item, row_index: 1 },
    { ...item, row_id: 0 }, { ...item, file: 'other.csv' }, { ...item, evidence: [7, null] },
    { ...item, evidence: [7, false] }, { ...item, issue: 'unrecognized' }, { ...item, evidence: [0] }]
  const body = { source: 'upload', profile: { file: 'test.csv' }, issues }
  const data = backendDiagnosis(body, false).data
  expect(data.issues.map(i => i.locations[0].lines)).toEqual([['7'], ['11'], [], [], [], [], [], [], []])
  expect(data.issues[3].locations[0].ids).toEqual(['0'])
  expect(data.issues[0].title).toBe('日期异常')
  expect(data.issues[0].locations[0].basis).toContain('invalid_date')
  expect(backendDiagnosis({ ...body, source: 'case' }, false).data.issues[0].locations[0].lines).toEqual([])
})

const upload = '/api/datasets/upload'
const fixture = (id: string, sheet?: number) => ({
  dataset_id: id, filename: sheet == null ? '中文.csv' : '季度.xlsx', size_bytes: 102,
  rows: 40, columns: 2, fields: ['编号', '金额'], encoding: sheet == null ? 'UTF-8' : null,
  types: { 编号: 'text', 金额: 'number' }, sheets: sheet == null ? [] : ['说明', '第二季度', '第三季度'],
  sheet_index: sheet ?? null, modes: ['diagnose'], source_lines: [2, 7],
  preview: [{ 金额: '0', 编号: '000' + (sheet ?? 1) }, { 编号: '<b>文本</b>', 金额: '' }],
})
const select = async (page: Page, name = '中文.csv', buffer = Buffer.from('编号,金额\n0001,0')) =>
  page.locator('input[type=file]').setInputFiles({ name, mimeType: 'application/octet-stream', buffer })

test('样例的补全复核只检查可定位的原始缺失位置，区分已观测值和人工遮蔽', () => {
  const result = {
    source: 'C', mode: 'real_completion', status: 'succeeded', row_ids: [7, 8],
    feature_names: ['Trihalomethanes', 'Open', 'Low', 'High'], prediction: [[-2, 18, 17, 15], [-3, 14, 10, 15]],
    imputed_cells: [
      { row_position: 0, row_id: 7, column_name: 'Trihalomethanes', predicted_value: -2 },
      { row_position: 0, row_id: 7, column_name: 'Open', predicted_value: 18 },
      { row_position: 0, row_id: 7, column_name: 'Low', predicted_value: 17 },
      { row_position: 1, row_id: 8, column_name: 'Open', predicted_value: 14 },
      { row_position: 1, row_id: 7, column_name: 'Trihalomethanes', predicted_value: -3 },
    ],
  }
  expect(sampleWarnings([result], 'WaterPotability.csv').map(w => w.line)).toEqual([7])
  expect(sampleWarnings([result], 'AAL_data.csv').map(w => w.field)).toEqual(['Open', 'Low'])
  expect(sampleWarnings([result], 'other.csv')).toEqual([])
  expect(sampleWarnings([{ ...result, mode: 'controlled_completion' }], 'A_data.csv')).toEqual([])
})

const ids = ['a', 'b', 'c'].map(letter => 'ds_' + letter.repeat(32))
async function installPresets(page: Page) {
  await page.addInitScript(content => {
    document.addEventListener('readystatechange', () => {
      if (document.readyState !== 'interactive') return
      const tag = document.createElement('meta')
      tag.name = 'da-dca-samples'
      tag.content = content
      document.head.appendChild(tag)
    })
  }, ids.join(','))
}

test('DCA-Bench 在预置案例中，重复选择不重发，错表和过期均不允许提交', async ({ page }) => {
  await installPresets(page)
  const api = await backend(page, async (route, path, verb) => {
    expect(verb).toBe('GET')
    const id = path.split('/')[3]
    expect(path).toBe('/api/datasets/' + id + '/preview')
    if (id === ids[2]) return route.fulfill({ status: 404, json: {} })
    const fields = Array.from({ length: 10 }, (_, i) => '字段' + i)
    const row = Object.fromEntries(fields.map(k => [k, '1']))
    return route.fulfill({ json: { ...fixture(id), filename: 'WaterPotability.csv', rows: 3276,
      columns: fields.length, fields, preview: [row, row], modes: ['anomaly', 'completion'] } })
  })
  await page.setViewportSize({ width: 360, height: 810 })
  await button(page, '上传文件').click()
  const group = page.getByRole('group', { name: 'DCA-Bench 预置案例' })
  await expect(group).toHaveCount(0)
  await button(page, '预置案例').click()
  const water = group.getByRole('button', { name: /水质检测/ })
  await water.click()
  await expect(water).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('#online-case')).toHaveValue(ids[0])
  await expect(button(page, '预置案例')).toHaveAttribute('aria-pressed', 'true')
  await expect(button(page, '开始数据治理')).toBeEnabled()
  await page.getByText('查看源数据前 2 行').click()
  await expect(page.getByRole('table', { name: '案例数据预览' })).toBeVisible()
  await water.click()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await group.getByRole('button', { name: /股票 A / }).click()
  await expect(page.getByRole('alert')).toContainText('样例名称或行列数')
  await expect(button(page, '开始数据治理')).toBeDisabled()
  await expect(page.getByRole('table', { name: '案例数据预览' })).toHaveCount(0)
  await group.getByRole('button', { name: /股票 AAL/ }).click()
  await expect(page.getByRole('alert')).toContainText('已过期')
  await expect(button(page, '开始数据治理')).toBeDisabled()
  expect(api.calls.filter(path => path.includes('/api/datasets/'))).toEqual(
    ids.map(id => 'GET /api/datasets/' + id + '/preview?limit=20'))
  api.verify()
})

test('预置文件从下拉框直接新建在线任务，刷新复用编号，切回普通案例后清空结果', async ({ page }) => {
  await installPresets(page)
  const fields = ['Date', 'Open', 'High', 'Low', 'Close', 'Volume', 'Name']
  const row = Object.fromEntries(fields.map(name => [name, '1']))
  const requests: unknown[] = []
  const api = await backend(page, async (route, path) => {
    if (path === '/api/datasets/' + ids[1] + '/preview') {
      return route.fulfill({ json: { ...fixture(ids[1]), filename: 'A_data.csv', rows: 1258, fields,
        columns: fields.length, numeric_columns: fields.slice(1, 6), modes: ['anomaly', 'completion'], preview: [row, row] } })
    }
    if (path === '/api/tasks') {
      requests.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 'new-stock' } })
    }
    return route.fulfill({ json: { status: 'succeeded', task_id: 'new-stock', request: { dataset_id: ids[1], mode: 'completion' } } })
  })
  await page.locator('#online-case').selectOption(ids[1])
  await expect(page.getByRole('button', { name: /股票 A / })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('#online-model')).toHaveValue('')
  await page.locator('#online-model').selectOption('team-other')
  await button(page, '真实缺失补全').click()
  await button(page, '开始数据治理').click()
  await expect(page.getByRole('dialog')).toContainText('A_data.csv')
  await expect(page.getByRole('dialog')).toContainText('源行号 1251')
  expect(requests).toEqual([])
  await button(page, '确认提交').click()
  await expect(page.getByRole('link', { name: '查看任务结果' })).toBeVisible()
  await page.reload()
  await expect(page.locator('#online-case')).toHaveValue(ids[1])
  await expect(page.locator('#online-goal')).toHaveValue('')
  await expect(page.getByRole('link', { name: '查看任务结果' })).toBeVisible()
  await page.locator('#online-case').selectOption('demo_01')
  await expect(page.locator('.job')).not.toContainText('new-stock')
  await expect(page.getByRole('group', { name: '案例任务类型' })).toHaveCount(0)
  expect(requests).toEqual([{ dataset_id: ids[1], mode: 'completion', model_id: 'team-other', params: {},
    goal: expect.stringContaining('仅补全原始缺失位置') }])
  expect(api.calls.filter(call => call.includes('/upload'))).toEqual([])
  api.verify()
})

test('换工作表会清除示例与列参数，检测标签不参与特征，真实治理不自动遮蔽数据', async ({ page }) => {
  const requests: unknown[] = []
  const api = await backend(page, async (route, path) => {
    if (path === upload || path.endsWith('/preview')) {
      const sheet = Number(new URL(route.request().url()).searchParams.get('sheet_index'))
      return route.fulfill({ json: {
        ...fixture('numeric', sheet), numeric_columns: ['金额'], modes: sheet === 1 ? ['diagnose'] : ['diagnose', 'anomaly', 'completion'],
      } })
    }
    if (path === '/api/tasks') {
      requests.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 'sheet-two' } })
    }
    return route.fulfill({ json: { status: 'succeeded', source: 'upload', request: { dataset_id: 'numeric', sheet_index: 2 } } })
  })
  await button(page, '上传文件').click()
  await select(page, '季度.xlsx')
  const advanced = page.getByText('高级参数设置', { exact: true })
  await advanced.click()
  const columns = page.getByRole('listbox', { name: /数值列/ })
  const label = page.getByRole('combobox', { name: /真实标签列/ })
  await columns.selectOption('金额')
  await label.selectOption('金额')
  await button(page, '填入示例').click()
  await button(page, '开始数据治理').click()
  await expect(page.getByRole('alert')).toContainText('标签列不能同时作为检测特征')
  const sheet = page.getByLabel('工作表', { exact: true })
  await sheet.selectOption('1')
  await expect(page.getByLabel('本次治理范围')).toContainText('仅支持规则诊断')
  await expect(page.locator('#online-goal')).toHaveValue('')
  await sheet.selectOption('2')
  await advanced.click()
  await expect(columns).toHaveValues([])
  await expect(label).toHaveValue('')
  await columns.selectOption('金额')
  await label.selectOption('编号')
  await submit(page)
  await page.getByRole('link', { name: '查看任务结果' }).waitFor()
  expect(requests).toEqual([{ dataset_id: 'numeric', sheet_index: 2, mode: 'anomaly', goal: expect.stringContaining('先执行规则诊断'),
    params: { numeric_columns: ['金额'], label_column: '编号' } }])
  api.verify()
})

test('同一上传表可选择真实补全或遮蔽评测，参数隔离且每次只提交一项', async ({ page }) => {
  const requests: unknown[] = []
  const api = await backend(page, async (route, path) => {
    if (path === upload || path.endsWith('/preview')) {
      return route.fulfill({ json: { ...fixture('matrix'), numeric_columns: ['编号', '金额'],
        modes: ['diagnose', 'completion', 'anomaly'] } })
    }
    if (path === '/api/tasks') {
      requests.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 'matrix-' + requests.length } })
    }
    return route.fulfill({ json: { status: 'succeeded', request: { dataset_id: 'matrix', mode: 'completion' },
      result: { source: 'C', mode: 'controlled_completion', status: 'succeeded', row_ids: [0, 'r2'],
        feature_names: ['编号', '金额'], imputed_mask: [[false, true], [false, false]], imputed_cell_count: 1,
        prediction: [[1, 0], [2, 30]], n_evaluated: 1, metrics: { n_evaluated: 1, mae: 0, rmse: 0 } } } })
  })
  await button(page, '上传文件').click()
  await select(page)
  await page.getByText('高级参数设置', { exact: true }).click()
  await page.getByLabel('真实标签列').selectOption('编号')
  await button(page, '真实缺失补全').click()
  await page.getByLabel('补全秩').fill('3')
  await button(page, '开始数据治理').click()
  await expect(page.getByRole('alert')).toContainText('补全秩应为 1 至 2')
  await page.getByLabel('补全秩').fill('1')
  await page.getByLabel('最大迭代次数').fill('120')
  await submit(page)
  await button(page, '遮蔽评测').click()
  await page.getByLabel('遮蔽比例').selectOption('0.3')
  await page.getByLabel('随机种子').fill('0')
  await submit(page)
  await page.getByRole('link', { name: '查看任务结果' }).waitFor()
  expect(requests).toEqual([
    { mode: 'completion', dataset_id: 'matrix', params: { rank: 1, n_iter_max: 120 }, goal: expect.stringContaining('原始缺失') },
    { mode: 'completion', dataset_id: 'matrix', params: { missing_rate: 0.3, seed: 0 }, goal: expect.stringContaining('遮蔽') },
  ])
  await page.getByRole('navigation').getByRole('link', { name: '算法实验' }).click()
  const table = page.getByRole('table', { name: /预测位置/ })
  await expect(table.locator('tbody td')).toHaveText(['0', '金额', '0'])
  api.verify()
})

test('分阶段验证后显示 D 复核记录，仅在标签列及验证范围一致时展示评分和报告', async ({ page }) => {
  const task_id = 'verified-d'
  const params = { label_column: '编号' }
  const result = {
    task_id, status: 'succeeded', source: 'upload',
    request: { dataset_id: 'scores', mode: 'anomaly', params },
    executions: [{ tool: 'run_anomaly', status: 'verified', params: { ...params },
      verification: { passed: true, checks: { metric_scope: true } } }],
    result: { source: 'D', status: 'succeeded', verified: true, metrics: { accuracy: 0.75 } },
  }
  const frames = [
    { event: 'message.start', stage: 'execution', message_id: 'e' },
    { event: 'message.data', stage: 'execution', message_id: 'e', data: { tool: 'run_anomaly' } },
    { event: 'message.data', stage: 'execution', message_id: 'e',
      data: { summary: { total_rows: 40, review_count: 4, alert_count: 1 } } },
    { event: 'message.end', stage: 'execution', message_id: 'e', status: 'completed' },
    { event: 'message.start', stage: 'verification', message_id: 'v' },
    { event: 'message.data', stage: 'verification', message_id: 'v', data: {
      passed: true, metrics: [{ name: 'accuracy', label: '准确率', value: 0.75 }],
      relationships: { proposed: 2, accepted: 1 },
      review_rows: [{ row_id: 0, priority: 'high', column: '金额', anomaly_type: 'iqr', score: 1.3 }],
    } },
    { event: 'message.end', stage: 'verification', message_id: 'v', status: 'completed' },
    { event: 'message.start', stage: 'report', message_id: 'r' },
    { event: 'message.data', stage: 'report', message_id: 'r',
      data: { kind: 'report', downloads: { json: '/api/tasks/verified-d/report?format=json' } } },
    { event: 'message.end', stage: 'report', message_id: 'r', status: 'completed' },
    { event: 'task.end', status: 'succeeded' },
  ].map((e,i) => 'id: ' + (i+1) + '\nevent: ' + e.event + '\ndata: ' +
    JSON.stringify({ ...e, event_id: i+1, task_id, round: 1 }) + '\n\n').join('')
  const api = await backend(page, async (route, path) => {
    if (path === upload || path.endsWith('/preview')) {
      return route.fulfill({ json: { ...fixture('scores'), numeric_columns: ['金额'], modes: ['diagnose','anomaly'] } })
    }
    if (path === '/api/tasks') return route.fulfill({ json: { task_id }, status: 202 })
    if (path.endsWith('/stream')) return route.fulfill({ contentType: 'text/event-stream', body: frames })
    return route.fulfill({ json: result })
  }, true)
  await button(page, '上传文件').click()
  await select(page)
  await page.getByText('高级参数设置', { exact: true }).click()
  await page.getByLabel('真实标签列').selectOption('编号')
  await submit(page)
  await expect(page.locator('[data-stage=execution]')).toContainText('共 40 行，待核查 4 行（优先核查 1 行，普通核查 3 行）')
  const check = page.locator('[data-stage=verification]')
  await expect(check).toContainText('准确率')
  await expect(check.getByRole('table').locator('tbody td')).toHaveText(['0','优先核查','金额','iqr','1.3'])
  const download = page.waitForEvent('download')
  await button(page, '下载 JSON').click()
  await download
  result.executions[0]!.params.label_column = '其他'
  await button(page, '重新查询').click()
  await expect(button(page, '下载 JSON')).toBeVisible()
  await expect(check).not.toContainText('准确率')
  await button(page, '下载 JSON').click()
  await expect(page.getByRole('alert')).toContainText('无法核实真值')
  api.verify()
})

test('统一能力按工作表重新确认，异常明细按源行查看且不推算全表异常占比', async ({ page }) => {
  const payloads: unknown[] = []
  const api = await backend(page, async (route, path) => {
    if (path === upload || path.endsWith('/preview')) {
      const sheet = Number(new URL(route.request().url()).searchParams.get('sheet_index'))
      return route.fulfill({ json: { ...fixture('unified-sheet',sheet), modes: sheet ? ['diagnose'] : ['governance'] } })
    }
    if (path === '/api/tasks') {
      payloads.push(route.request().postDataJSON())
      return route.fulfill({ json: { task_id: 'flow-sheet' } })
    }
    return route.fulfill({ json: { status: 'succeeded', source:'upload', request:{dataset_id:'unified-sheet',sheet_index:0},
      ...(path.endsWith('/result') ? { profile:{row_count:40,sheet_index:0},
        issues:[{issue:'iqr_outlier',file:'季度.xlsx',field:'金额',evidence:[2,24]}],completion:{status:'skipped'} } : {}) } })
  })
  await button(page,'上传文件').click()
  await select(page,'季度.xlsx')
  await button(page,'开始数据治理').click()
  await button(page,'确认提交').click()
  await page.getByRole('link',{name:'查看任务结果'}).waitFor()
  expect(payloads).toHaveLength(1)
  expect(payloads[0]).toMatchObject({mode:'governance',dataset_id:'unified-sheet',sheet_index:0})
  await expect(page.getByRole('list',{name:'智能治理流程'})).toContainText('已跳过')
  await page.getByRole('link',{name:'查看任务结果'}).click()
  await button(page,'异常数据').click()
  await expect(page.getByLabel('异常数据概览')).not.toContainText('%')
  const rows = page.getByRole('table',{name:'异常数据明细'}).locator('tbody tr')
  await expect(rows).toHaveCount(2)
  await expect(rows.first()).toContainText('源文件行 2')
  await rows.first().getByRole('button').click()
  await expect(page.getByRole('dialog')).toContainText('0000')
  await page.keyboard.press('Escape')
  await page.getByRole('navigation').getByRole('link',{name:'工作台',exact:true}).click()
  await page.getByLabel('工作表',{exact:true}).selectOption('1')
  await expect(button(page,'开始数据治理')).toBeEnabled()
  await expect(page.getByRole('link',{name:'查看任务结果'})).toHaveCount(0)
  api.verify()
})

test('上传诊断按源行号匹配预览，空行、范围外行号及其他文件不会串行', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    if (path === upload || path.endsWith('/preview')) return route.fulfill({ json: fixture('line-demo') })
    if (path === '/api/tasks') return route.fulfill({ status: 202, json: { task_id: 'check-lines' } })
    const issues = [
      { issue: 'missing', field: '金额', file: '中文.csv', count: 2, evidence: [7, 32] },
      { issue: 'duplicate', field: ['编号', '金额'], file: '归档.csv', count: 1, evidence: [2] },
    ]
    return route.fulfill({ json: { status: 'succeeded', source: 'upload', request: { dataset_id: 'line-demo' },
      ...(path.endsWith('/result') ? { issues, result: { issues }, explanation: { recommendation: '先核对金额来源' } } : {}) } })
  })
  await button(page, '上传文件').click()
  await select(page)
  await submit(page)
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await expect(button(page, '查看证据')).toHaveCount(2)
  await button(page, '查看证据').first().click()
  const dialog = page.getByRole('dialog')
  const table = dialog.getByRole('table', { name: '原始记录' })
  await expect(table.locator('th')).toHaveText(['来源行号', '编号', '金额'])
  await expect(table.locator('tbody td')).toHaveText(['7', '<b>文本</b>', '空值'])
  await expect(table.locator('td.highlight')).toHaveText('空值')
  await expect(dialog).toContainText('7、32')
  await expect(dialog).toContainText('已定位 1 / 2 条')
  await expect(dialog).toContainText('预览未能匹配全部源行')
  await expect(dialog).toContainText('任务整体建议')
  await expect(dialog).toContainText('先核对金额来源')
  await expect(dialog).not.toContainText(/row_id|0001/)
  await button(page, '下一条证据').click()
  await expect(dialog).toContainText('归档.csv')
  await expect(table).toHaveCount(0)
  await expect(dialog).not.toContainText(/0001|<b>文本/)
  api.verify()
})

test('订单七组规则在实时诊断与历史记录沿用相同的源行号，业务标识单独保留', async ({ page }) => {
  const lines = [4, 6, 7, 8, 9, 10, 11]
  const rules = ['', '', 'whitespace', 'mixed_numeric', 'invalid_date', '', '']
  const issues = lines.map((n, i) => ({
    issue: rules[i] ? 'type_or_format_error' : ['missing', 'duplicate'][i] || 'iqr_outlier',
    field: '金额', file: '中文.csv', rule: rules[i], evidence: [n], ...(i === 3 ? { source_lines: [n] } : {}),
  }))
  const api = await backend(page, async (route, path) => {
    if (path === upload || path.endsWith('/preview')) return route.fulfill({ json: {
      ...fixture('orders'), source_lines: lines, preview: lines.map(n => ({ 编号: '业务-' + (40 - n), 金额: '金额-' + n })),
    } })
    if (path === '/api/tasks') return route.fulfill({ status: 202, json: { task_id: 'check-orders' } })
    const all = [...issues, { ...issues[2], row_id: '007' }, { ...issues[2], evidence: [7, -1] },
      { ...issues[2], evidence: [7, null] }]
    return route.fulfill({ json: { status: 'succeeded', source: 'upload', request: { dataset_id: 'orders' },
      ...(path.endsWith('/result') ? { profile: { file: '中文.csv' }, issues: all, result: { issues: all } } : {}) } })
  })
  await button(page, '上传文件').click()
  await select(page)
  await submit(page)
  await page.getByRole('link', { name: '查看任务结果' }).click()
  for (const saved of [false, true]) {
    if (saved) {
      await button(page, '历史结果').click()
      await page.locator('.history-dialog .open').click()
      await page.locator('.history-dialog .tabs').getByText('诊断结果').click()
    }
    const view = saved ? page.locator('.history-dialog') : page.locator('.remote')
    const rows = view.locator('table[aria-label="问题清单"] tbody tr')
    await expect(rows).toHaveCount(10)
    for (const [i, n] of lines.entries()) {
      await expect(rows.nth(i)).toContainText('来源行号 ' + n)
      await rows.nth(i).getByText('查看证据').click()
      const drawer = view.locator('dialog.evidence-drawer[open]')
      await expect(drawer.locator('dd').last()).toHaveText(String(n))
      if (rules[i]) await expect(drawer).toContainText(rules[i])
      if (saved) {
        await expect(drawer).toContainText('未附带原始预览')
        await expect(drawer).not.toContainText('业务-')
      } else await expect(drawer.locator('td.highlight')).toHaveText('金额-' + n)
      await drawer.getByLabel('关闭证据详情').click()
    }
    await expect(rows.nth(7)).toContainText('原行标识 007')
    for (const i of [7, 8, 9]) await expect(rows.nth(i)).not.toContainText('来源行号')
  }
  api.verify()
})

test('文件诊断中断时显示具体原因，待复核说明允许空参数，刷新不会重提', async ({ page }) => {
  const task_id = 'review-upload'
  const report = {
    task_id, status: 'needs_review', source: 'upload', message: '候选问题分析失败：APIConnectionError',
    request: { dataset_id: 'csv-review', mode: 'diagnose', params: {} }, issues: [],
  }
  const url = '/api/tasks/' + task_id + '/report?format='
  const stream = [
    { event: 'message.start', message_id: 'a', stage: 'analysis', index: 1 },
    { event: 'message.end', message_id: 'a', stage: 'analysis', status: 'needs_review', text: '已读取文件' },
    { event: 'message.start', message_id: 'r', stage: 'report', index: 2 },
    { event: 'message.data', message_id: 'r', stage: 'report', data: { kind: 'review', downloads: { json: url + 'json' } } },
    { event: 'message.end', message_id: 'r', stage: 'report', status: 'completed' },
    { event: 'task.end', status: 'needs_review', message: '请人工复核' },
  ].map((data, i) => 'id: ' + (i + 1) + '\nevent: ' + data.event + '\ndata: ' +
    JSON.stringify({ ...data, event_id: i + 1, task_id }) + '\n\n').join('')
  const api = await backend(page, async (route, path) => {
    if (path === upload || path.endsWith('/preview')) return route.fulfill({ json: fixture('csv-review') })
    if (path === '/api/tasks') return route.fulfill({ status: 202, json: { task_id } })
    if (path.endsWith('/stream')) return route.fulfill({ contentType: 'text/event-stream', body: stream })
    return route.fulfill({ json: report })
  }, true)
  await button(page, '上传文件').click()
  await select(page)
  await submit(page)
  await expect(page.locator('.job')).toContainText('模型连接失败，诊断未完成')
  await expect(page.locator('.job')).toContainText('APIConnectionError')
  await expect(page.locator('.messages article')).toHaveCount(2)
  const download = page.waitForEvent('download')
  await button(page, '下载 JSON').click()
  expect((await download).suggestedFilename()).toBe('DA-Agent-review-upload-review.json')
  await page.reload()
  await expect(page.locator('.job')).toContainText('模型连接失败，诊断未完成')
  expect(api.calls.filter(c => c.startsWith('POST '))).toEqual(['POST ' + upload, 'POST /api/tasks'])
  api.verify()
})

test('中文 CSV 走浏览器 multipart，保留前导零和源行号，同名重新选择只提交最新编号', async ({ page }) => {
  const payloads: unknown[] = []
  const forms: string[] = []
  let n = 0
  const api = await backend(page, async (route, path) => {
    if (path === upload) {
      forms.push(route.request().headers()['content-type'] + ' ' + route.request().postDataBuffer()?.toString())
      return route.fulfill({ status: 201, json: fixture('csv-' + ++n) })
    }
    if (path.endsWith('/preview')) return route.fulfill({ json: fixture('csv-' + n) })
    if (path === '/api/tasks') {
      payloads.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 'csv-task' } })
    }
    return route.fulfill({ json: { status: 'completed', request: { dataset_id: 'csv-2' }, issues: [] } })
  })
  await button(page, '上传文件').click()
  await expect(page.getByRole('radio')).toHaveCount(0)
  await select(page)
  const table = page.getByRole('table', { name: '上传数据预览' })
  await expect(table.getByRole('row').nth(1).getByRole('cell')).toHaveText(['2','0001','0'])
  await expect(table.getByRole('row').nth(2).getByRole('cell')).toHaveText(['7','<b>文本</b>','空值'])
  await expect(table.locator('b')).toHaveCount(0)
  await select(page)
  await expect.poll(() => n).toBe(2)
  await expect(button(page, '开始数据治理')).toBeEnabled()
  expect(forms[0]).toMatch(/^multipart\/form-data; boundary=\S+/)
  expect(forms[0]).toContain('name="file"; filename="中文.csv"')
  expect(forms[0]).toContain('编号,金额')
  expect(forms[0]).not.toContain('sheet_index')
  expect(api.calls).toContain('GET /api/datasets/csv-2/preview?limit=20')
  expect(payloads).toHaveLength(0)
  await submit(page)
  await expect(page.getByText('任务完成', { exact: true })).toBeVisible()
  expect(payloads).toEqual([{ dataset_id: 'csv-2', mode: 'diagnose', params: {}, goal: '检查缺失值、重复记录和数值离群点' }])
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toMatch(/<b>文本|中文.csv|0001,0/)
  await button(page, '预置案例').click()
  await expect(table).toHaveCount(0)
  await expect(page.locator('#online-case')).toBeVisible()
  await expect(page.getByText('任务完成', { exact: true })).toHaveCount(0)
  api.verify()
})

test('JSON、JSONL 和 NDJSON 原样上传，逻辑行号从 2 开始，预览与诊断按同一行定位', async ({ page }) => {
  const first = { 编号: '0007', 订单: { 金额: 0 }, 标签: ['<b>原文</b>'] }
  const last = { 编号: '0008', 订单: { 金额: null } }
  const lines = [first, {}, last].map(item => JSON.stringify(item)).join('\n\n')
  const samples = [
    { name: '订单.JSON', raw: '\uFEFF' + JSON.stringify({ records: [first, {}, last] }, null, 2) },
    { name: '订单.jsonl', raw: lines },
    { name: '订单.ndjson', raw: lines + '\n' },
  ]
  const forms: string[] = []
  const payloads: unknown[] = []
  const api = await backend(page, async (route, path) => {
    if (path === upload) {
      forms.push(route.request().headers()['content-type'] + ' ' + route.request().postDataBuffer()?.toString())
    }
    const sample = samples[forms.length - 1]
    const dataset_id = 'json-' + forms.length
    if (path === upload || path.endsWith('/preview')) {
      const meta = {
        dataset_id, filename: sample.name, size_bytes: Buffer.byteLength(sample.raw), rows: 3, columns: 3,
        fields: ['编号', '订单.金额', '标签'], types: { 编号: 'text', '订单.金额': 'integer', 标签: 'text' },
        encoding: forms.length === 1 ? 'utf-8-sig' : 'utf-8', numeric_columns: ['订单.金额'],
        modes: ['diagnose'], sheets: [], sheet_index: null, sheet: null,
      }
      if (path === upload) return route.fulfill({ status: 201, json: meta })
      return route.fulfill({ json: { ...meta, source_lines: [2, 3, 4], preview: [
        { 标签: JSON.stringify(first.标签), '订单.金额': '0', 编号: first.编号 },
        { 编号: '', '订单.金额': '', 标签: '' }, { 编号: last.编号, '订单.金额': '', 标签: '' },
      ] } })
    }
    if (path === '/api/tasks') {
      payloads.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 'json-check' } })
    }
    const issues = [{ issue: 'missing', file: sample.name, field: '订单.金额', count: 2, evidence: [3, 4] }]
    return route.fulfill({ json: { task_id: 'json-check', status: 'succeeded', source: 'upload',
      request: { dataset_id, mode: 'diagnose' }, profile: { file: sample.name }, issues, result: { issues } } })
  })
  await page.setViewportSize({ width: 360, height: 820 })
  await button(page, '上传文件').click()
  const table = page.getByRole('table', { name: '上传数据预览' })
  await expect(page.locator('input[type=file]')).toHaveAttribute('accept', /\.json,\.jsonl,\.ndjson/)
  for (const [i, sample] of samples.entries()) {
    if (sample.name.endsWith('.ndjson')) {
      await page.locator('.drop').evaluate((el, { name, raw }) => {
        const dataTransfer = new DataTransfer()
        dataTransfer.items.add(new File([raw], name, { type: 'application/x-ndjson' }))
        el.dispatchEvent(new DragEvent('drop', { dataTransfer, bubbles: true }))
      }, sample)
    } else await select(page, sample.name, Buffer.from(sample.raw))
    await expect.poll(() => forms.length).toBe(i + 1)
    await expect(table.locator('th').first()).toHaveText('逻辑行号')
    await expect(table.locator('tbody tr').nth(0).locator('td')).toHaveText(['2', '0007', '0', '["<b>原文</b>"]'])
    await expect(table.locator('tbody tr').nth(1).locator('td')).toHaveText(['3', '空值', '空值', '空值'])
    await expect(table.locator('tbody tr').nth(2).locator('td')).toHaveText(['4', '0008', '空值', '空值'])
    await expect(table.locator('b')).toHaveCount(0)
    await expect(page.getByLabel('工作表', { exact: true })).toHaveCount(0)
    expect(forms[i]).toMatch(/^multipart\/form-data; boundary=\S+/)
    expect(forms[i]).toContain('name="file"; filename="' + sample.name + '"')
    expect(forms[i]).toContain(sample.raw)
    expect(forms[i]).not.toContain('sheet_index')
    expect(api.calls).toContain('GET /api/datasets/json-' + (i + 1) + '/preview?limit=20')
  }
  expect(payloads).toHaveLength(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await submit(page)
  await page.getByRole('link', { name: '查看任务结果' }).click()
  expect(payloads).toEqual([{ dataset_id: 'json-3', mode: 'diagnose', params: {}, goal: expect.any(String) }])
  await expect(page.getByRole('table', { name: '问题清单' })).toContainText('逻辑行号 3、4')
  await button(page, '查看证据').click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('逻辑行号对应导出表')
  await expect(dialog.locator('th').first()).toHaveText('逻辑行号')
  await expect(dialog.locator('tbody tr').last()).toContainText('0008')
  api.verify()
})

test('从 Excel 更换为 JSON 时清除工作表，服务端解析失败或预览行号错位会阻止提交', async ({ page }) => {
  let count = 0
  const api = await backend(page, async (route, path) => {
    if (path === upload) count++
    if (count === 1) return route.fulfill({ json: fixture('sheet', 0) })
    if (path === upload && count === 2) {
      return route.fulfill({ status: 422, json: { detail: 'JSON 对象含重复字段' } })
    }
    return route.fulfill({ json: { ...fixture('misaligned'), filename: '错误.json', source_lines: [1, 2] } })
  })
  await button(page, '上传文件').click()
  await select(page, '季度.xlsx')
  await expect(button(page, '开始数据治理')).toBeEnabled()
  await select(page, '错误.json', Buffer.from('{"x":1,"x":2}'))
  await expect(page.getByRole('alert')).toContainText('JSON 对象含重复字段（HTTP 422）')
  await expect(page.getByLabel('工作表', { exact: true })).toHaveCount(0)
  await expect(button(page, '开始数据治理')).toBeDisabled()
  await select(page, '错误.json', Buffer.from('[{"x":1},{"x":2}]'))
  await expect(page.getByRole('alert')).toContainText('逻辑行号无法对应')
  await expect(page.getByRole('table', { name: '上传数据预览' })).toHaveCount(0)
  await expect(button(page, '开始数据治理')).toBeDisabled()
  expect(api.calls).not.toContain('POST /api/tasks')
  api.verify()
})

test('Excel 首表为空时可指定第二张表，快速切表中断旧预览，提交含工作表且没有案例编号', async ({ page }) => {
  const payloads: unknown[] = []
  let uploads = 0
  let release!: () => void
  const block = new Promise<void>(resolve => { release = resolve })
  const api = await backend(page, async (route, path) => {
    if (path === upload) {
      if (++uploads === 1) return route.fulfill({ status: 422, json: { detail: '所选表为空' } })
      expect(route.request().postDataBuffer()?.toString()).toMatch(/name="sheet_index"\r\n\r\n1/)
      return route.fulfill({ status: 201, json: fixture('book', 1) })
    }
    if (path.endsWith('/preview')) {
      const index = Number(new URL(route.request().url()).searchParams.get('sheet_index'))
      if (index === 0) await block
      return route.fulfill({ json: fixture('book', index) })
    }
    if (path === '/api/tasks') {
      payloads.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 'workbook' } })
    }
    return route.fulfill({ json: { status: 'succeeded', request: { dataset_id: 'book', sheet_index: 1 } } })
  })
  await button(page, '上传文件').click()
  await select(page, '季度.xlsx')
  await expect(page.getByRole('alert')).toContainText('所选表为空')
  await page.locator('#sheet-number').fill('1')
  await button(page, '重新上传').click()
  const sheets = page.getByLabel('工作表', { exact: true })
  const table = page.getByRole('table', { name: '上传数据预览' })
  await expect(table).toContainText('0001')
  await sheets.selectOption('0')
  await expect.poll(() => api.calls.some(p => p.includes('sheet_index=0'))).toBe(true)
  await expect(button(page, '开始数据治理')).toBeDisabled()
  await expect(table).toHaveCount(0)
  await sheets.selectOption('2')
  await expect(table).toContainText('0002')
  release()
  await expect(sheets).toHaveValue('2')
  await sheets.selectOption('1')
  await expect(table).toContainText('0001')
  expect(uploads).toBe(2)
  await page.locator('#online-model').selectOption('team-other')
  await page.locator('#online-goal').fill('核对金额')
  await submit(page)
  await expect(page.getByText('任务完成', { exact: true })).toBeVisible()
  expect(payloads).toEqual([{ dataset_id: 'book', sheet_index: 1, mode: 'diagnose', goal: '核对金额', params: {}, model_id: 'team-other' }])
  api.verify()
})

test('拒绝重复源行号和缺字段的预览，不将表格顺序当作记录标识', async ({ page }) => {
  let attempt = 0
  const api = await backend(page, async (route, path) => {
    const data = fixture('lines')
    if (path.endsWith('/preview')) {
      if (!attempt++) data.source_lines = [2, 2]
      else data.fields = ['编号', '缺字段']
    }
    return route.fulfill({ json: data })
  })
  await button(page, '上传文件').click()
  for (const name of ['重复.csv', '缺列.csv']) {
    await select(page, name)
    await expect(page.getByRole('alert')).toContainText('源行号无法对应')
    await expect(button(page, '开始数据治理')).toBeDisabled()
    await expect(page.getByRole('table', { name: '上传数据预览' })).toHaveCount(0)
  }
  expect(attempt).toBe(2)
  api.verify()
})

test('Excel 结果和两种报告必须匹配文件及工作表，切表后清空任务', async ({ page }) => {
  const task_id = 'book-report'
  let sheet: number | undefined
  const api = await backend(page, async (route, path) => {
    if (path === upload || path.endsWith('/preview')) {
      return route.fulfill({ json: fixture('book', Number(new URL(route.request().url()).searchParams.get('sheet_index'))) })
    }
    if (path === '/api/tasks') return route.fulfill({ status: 202, json: { task_id } })
    const data = { task_id, status: 'succeeded', request: { dataset_id: 'book', sheet_index: sheet }, issues: [] }
    if (route.request().url().endsWith('format=md')) {
      return route.fulfill({ contentType: 'text/markdown', body: '# 诊断\n~~~json\n' + JSON.stringify(data) + '\n~~~' })
    }
    return route.fulfill({ json: data })
  })
  await button(page, '上传文件').click()
  await select(page, '季度.xlsx')
  await submit(page)
  await expect(page.getByText(/缺少文件或工作表编号/).first()).toBeVisible()
  sheet = 0
  await page.reload()
  await expect(page.getByText('任务完成', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: '治理报告' }).first().click()
  await button(page, '预览 Markdown').click()
  await expect(page.locator('main pre').first()).toContainText('book-report')
  sheet = 1
  for (const name of ['下载 JSON', '预览 Markdown']) {
    await button(page, name).click()
    await expect(page.getByRole('alert')).toContainText('文件或工作表不一致')
    await expect(page.locator('main pre')).toHaveCount(0)
  }
  await page.getByRole('link', { name: '返回工作台' }).click()
  await page.getByLabel('工作表', { exact: true }).selectOption('1')
  await expect(page.locator('.job')).toContainText('提交后将自动查询进度')
  await expect(page.locator('.job')).not.toContainText(/book-report|查看报告|查看任务结果/)
  await page.getByRole('link', { name: '治理报告' }).first().click()
  await expect(page.getByText(/尚未选择后端任务/)).toBeVisible()
  await expect(button(page, '下载 JSON')).toHaveCount(0)
  api.verify()
})

test('超限与过期文件预览均禁止提交，切回案例后忽略迟到的上传', async ({ page }) => {
  let release!: () => void
  const block = new Promise<void>(resolve => { release = resolve })
  let n = 0
  const api = await backend(page, async (route, path) => {
    if (path === upload) {
      if (++n === 2) await block
      return route.fulfill({ status: 201, json: fixture('abc') })
    }
    return route.fulfill({ status: 404, json: {} })
  })
  await page.setViewportSize({ width: 360, height: 820 })
  await button(page, '上传文件').click()
  await select(page, '超限.csv', Buffer.alloc(10485761))
  await expect(page.getByRole('alert')).toContainText('10 MiB')
  await select(page, '错误.pdf')
  await expect(page.getByRole('alert')).toContainText('仅支持')
  expect(n).toBe(0)
  await select(page, '中文.tsv')
  await expect(page.getByRole('alert')).toContainText('已过期')
  await expect(button(page, '开始数据治理')).toBeDisabled()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await select(page)
  await expect.poll(() => n).toBe(2)
  await button(page, '预置案例').click()
  release()
  await button(page, '上传文件').click()
  await expect(button(page, '开始数据治理')).toBeDisabled()
  await expect(page.getByRole('table')).toHaveCount(0)
  expect(api.calls.filter(path => path.endsWith('preview?limit=20'))).toHaveLength(1)
  api.verify()
})

import { expect, test, type Page } from '@playwright/test'
import { backend, button, submit } from './backend-fixtures'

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
  await expect(button(page, '提交任务')).toBeEnabled()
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
  await expect(button(page, '提交任务')).toBeDisabled()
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
    await expect(button(page, '提交任务')).toBeDisabled()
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
  await expect(button(page, '提交任务')).toBeDisabled()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await select(page)
  await expect.poll(() => n).toBe(2)
  await button(page, '预置案例').click()
  release()
  await button(page, '上传文件').click()
  await expect(button(page, '提交任务')).toBeDisabled()
  await expect(page.getByRole('table')).toHaveCount(0)
  expect(api.calls.filter(path => path.endsWith('preview?limit=20'))).toHaveLength(1)
  api.verify()
})

import { test, expect } from '@playwright/test'
import { createServer } from 'node:http'
import { backend, button, cases, models, recover, submit } from './backend-fixtures'

function replay(task_id: string, rounds = 1, end = 'succeeded') {
  const frames: string[] = []
  const frame = (event: string, fields: object) => {
    const event_id = frames.length + 1
    const data = { task_id, event, event_id, time: new Date().toISOString(), ...fields }
    frames.push('id: ' + event_id + '\nevent: ' + event + '\ndata: ' + JSON.stringify(data) + '\n\n')
  }
  let index = 0
  function card(stage: string, title: string, round: number, data?: object, status = 'completed') {
    const scope = { message_id: 'm-' + ++index, stage, round }
    frame('message.start', { ...scope, index, title })
    if (data) frame('message.data', { ...scope, data })
    if (stage === 'analysis') {
      frame('message.data', { ...scope, data: { issues: [{ field: '编号', count: null, issue: '需复查' }] } })
    }
    frame('message.delta', { ...scope, text: '第一段' })
    frame('message.delta', { ...scope, text: '\n第二段' })
    frame('message.end', { ...scope, status, text: '定稿 ' + title })
  }
  card('analysis', '质量分析', 0, { file: 'sample.csv', fields: ['编号', '金额'], rows: 640,
    metrics: [{ label: '缺失率', display_value: '2.5%', value: .025 }], types: { 编号: 'text' }, iqr_skipped: { 编号: '无有效值' } })
  for (let round = 1; round <= rounds; round++) {
    card('plan', '检查计划', round, { tool: '检查列', params: { seed: 0, api_key: '不能外露' }, reason: '禁止展示' })
    card('execution', '执行工具', round, { verification: 'pending', tool: '列检查', groups: [
      { issue: 'duplicate', field: ['编号', '金额'], count: 12, evidence: [1, 22, 39] },
    ] })
    const ok = round === rounds && end === 'succeeded'
    card('verification', '验证结果', round, { passed: ok, checks: [{ label: '列数一致', passed: ok }] }, ok ? 'completed' : 'rejected')
  }
  if (end !== 'failed') {
    card('conclusion', '治理结论', 0)
    const path = '/api/tasks/' + task_id + '/report?format='
    card('report', '报告就绪', 0, { kind: end === 'needs_review' ? 'review' : 'report', downloads: { md: path + 'md', json: path + 'json' } })
  }
  frame('task.end', { status: end, message: '服务端已停止执行' })
  return frames
}
const sse = 'text/event-stream'

test('真实 EventSource 断线后带游标重连，不重复创建任务；刷新从头重放并下载后端文件', async ({ page, baseURL }) => {
  const frames = replay('stream1')
  const cursors: string[] = []
  let resume!: () => void
  const wait = new Promise<void>(resolve => { resume = resolve })
  // Observe the actual reconnect header on the wire, without route interception.
  let submissions = 0
  const server = createServer(async (req, res) => {
    const path = new URL(req.url!, 'http://localhost').pathname
    function respond(json: unknown, status = 200) {
      res.writeHead(status, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify(json))
    }
    if (path === '/health') return respond({ status: 'ok' })
    if (path === '/api/models') return respond(models)
    if (path === '/api/cases') return respond(cases)
    if (path === '/api/tasks') { submissions++; return respond({ task_id: 'stream1' }, 202) }
    if (path.endsWith('/stream')) {
      cursors.push(String(req.headers['last-event-id'] || ''))
      res.writeHead(200, { 'Content-Type': sse, 'Cache-Control': 'no-cache' })
      if (cursors.length === 1) return res.end('retry: 200\n\n: keep-alive\n\n' + frames.slice(0,5).join(''))
      if (cursors.length === 2) await wait
      return res.end(frames.slice(cursors.length === 2 ? 4 : 0).join(''))
    }
    if (path.endsWith('/report')) return respond({ task_id: 'stream1', message: '后端原始报告' })
    if (path.startsWith('/api/')) return respond({ status: 'succeeded', request: { case_id: 'demo_01' } })
    const file = await fetch(baseURL + path)
    res.writeHead(file.status, { 'Content-Type': file.headers.get('content-type') ?? 'text/plain' })
    res.end(Buffer.from(await file.arrayBuffer()))
  })
  await new Promise<void>(done => server.listen(0, '127.0.0.1', done))
  const address = server.address()
  if (!address || typeof address === 'string') throw Error('无法启动测试服务')
  try {
    await page.goto('http://127.0.0.1:' + address.port)
    await button(page, '后端联调').click()
    await page.locator('#online-goal').fill('检查数据')
    await submit(page)
    const cards = page.locator('.messages article')
    await expect(cards).toHaveCount(1)
    const flow = page.getByRole('list', { name: '智能治理流程' })
    await expect(flow.locator('small').first()).toHaveText('执行中')
    await expect(cards).toContainText('第一段 第二段')
    await expect(cards).toContainText('640')
    await expect(cards).toContainText('待核查问题')
    await expect(cards).toContainText('2.5%')
    await expect(button(page, '下载 JSON')).toHaveCount(0)
    await expect.poll(() => cursors).toEqual(['','5'])
    resume()
    await expect(cards).toHaveCount(6)
    await expect(cards.first()).toContainText('定稿 质量分析')
    await expect(cards.first()).not.toContainText('第一段')
    await expect(page.locator('.messages')).not.toContainText(/禁止展示|不能外露/)
    await expect(cards.nth(2)).toContainText('验证通过')
    await expect(flow.locator('small').nth(3)).toHaveText('验证已通过')
    await expect(cards.nth(2)).toContainText('1、22、39')
    await expect(flow.locator('small').last()).toHaveText('报告已就绪')
    const download = page.waitForEvent('download')
    await button(page, '下载 JSON').click()
    const file = await download
    expect(file.suggestedFilename()).toBe('DA-Agent-stream1.json')
    await page.reload()
    await expect(cards).toHaveCount(6)
    expect(cursors).toEqual(['','5',''])
    expect(submissions).toBe(1)
  } finally { resume(); server.close(); server.closeAllConnections() }
})

test('按轮次更新、待复核和失败分支，切换案例清空卡片', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    const task = path.split('/')[3]
    const state = task === 'two' ? 'succeeded' : task === 'review' ? 'needs_review' : 'failed'
    if (path.endsWith('/stream')) return route.fulfill({ contentType: sse, body: replay(task, task === 'two' ? 2 : 1, state).join('') })
    return route.fulfill({ json: { status: state, request: { case_id: 'demo_01' } } })
  }, true)
  const cards = page.locator('.messages article')
  await recover(page, 'two')
  await expect(cards).toHaveCount(9)
  await expect(cards.nth(2)).toContainText('验证未通过')
  await expect(cards.nth(5)).toContainText('验证通过')
  const verdict = page.getByRole('list', { name: '智能治理流程' }).locator('small').nth(3)
  await expect(verdict).toHaveText('验证已通过')
  await recover(page, 'review')
  await expect(cards).toHaveCount(6)
  await expect(cards.last()).toContainText('待人工复核')
  await expect(verdict).toHaveText('阶段待复核')
  await expect(cards.nth(2)).not.toContainText('列检查')
  await recover(page, 'failed')
  await expect(cards).toHaveCount(4)
  await expect(verdict).not.toContainText('通过')
  await expect(button(page, '下载 JSON')).toHaveCount(0)
  await page.locator('#online-case').selectOption('demo_02')
  await expect(cards).toHaveCount(0)
  api.verify()
})

test('切换任务后忽略迟到的流；字段冲突、验证失败和无下载地址都不能放出报告', async ({ page }) => {
  let release!: () => void
  const wait = new Promise<void>(resolve => { release = resolve })
  const api = await backend(page, async (route, path) => {
    const id = path.split('/')[3]
    if (path.endsWith('/stream')) {
      if (id === 'late') await wait
      let body = replay(id).join('').replaceAll('质量分析', id + ' 分析')
      if (id === 'bad') body = body.replaceAll('"passed":true', '"passed":false')
      if (id === 'nodownload') body = body.replaceAll('"downloads"', '"absent"')
      return route.fulfill({ contentType: sse, body })
    }
    return route.fulfill({ json: { status: 'succeeded', request: { case_id: id === 'mismatch' ? 'demo_02' : 'demo_01' } } })
  }, true)
  await recover(page, 'late')
  await expect.poll(() => api.calls.some(c => c.endsWith('/late/stream'))).toBe(true)
  await recover(page, 'nodownload')
  await expect(page.locator('.messages')).toContainText('nodownload 分析')
  release()
  await expect(page.locator('.messages')).not.toContainText('late 分析')
  await expect(button(page, '下载 JSON')).toHaveCount(0)
  await recover(page, 'mismatch')
  await expect(page.getByRole('alert')).toContainText('任务与当前案例不一致')
  await expect(page.locator('.messages')).toHaveCount(0)
  await recover(page, 'bad')
  await expect(page.getByText('任务失败', { exact: true })).toBeVisible()
  await expect(button(page, '下载 JSON')).toHaveCount(0)
  expect(api.calls.some(call => call.startsWith('POST'))).toBe(false)
  api.verify()
})

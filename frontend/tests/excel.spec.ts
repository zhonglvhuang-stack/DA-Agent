import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { backend, button, link, recover } from './backend-fixtures'

const mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
const bytes = Buffer.from([80, 75, 3, 4, 0, 255, 128, 10])
const pathOf = (id: string) => '/api/tasks/' + id + '/report?format=xlsx'

test('恢复任务时区分四种 Excel 下载，轮询和结果链接均保留原有报告入口', async ({ page }) => {
  const cases = [
    ['diagnose', '诊断结果'], ['completion', '补全后'], ['anomaly', '异常检测'],
    ['masked', '实验对照'], ['controlled', '实验对照'],
  ]
  const api = await backend(page, async (route, path) => {
    const id = path.split('/')[3]
    if (path.endsWith('/report')) return route.fulfill({ contentType: mime, body: bytes })
    const mode = ['masked', 'controlled'].includes(id) ? 'completion' : id
    const request = { case_id: 'demo_01', mode, params: id === 'masked' ? { missing_rate: .2 } : {} }
    const result = path.endsWith('/result')
    return route.fulfill({ json: { task_id: id, status: 'succeeded',
      request: result ? request : undefined, excel_url: result === (id !== 'diagnose') ? pathOf(id) : undefined,
      result: id === 'controlled' && result ? { mode: 'controlled_completion' } : undefined } })
  })
  for (const [id, label] of cases) {
    await recover(page, id)
    await expect(page.getByRole('link', { name: '查看报告', exact: true })).toBeVisible()
    await link(page, '治理报告').click()
    const excel = button(page, '下载' + label + ' Excel')
    await expect(excel).toBeVisible()
    if (id === 'diagnose') {
      await page.reload()
      await expect(excel).toBeVisible()
    }
    for (const name of ['预览 Markdown', '下载 JSON', '下载 Markdown']) await expect(button(page, name)).toBeVisible()
    expect(api.calls).not.toContain('GET ' + pathOf(id))
    const event = page.waitForEvent('download')
    await excel.click()
    const file = await event
    expect(file.suggestedFilename()).toBe('DA-Agent-' + id + '.xlsx')
    expect(await readFile(await file.path())).toEqual(bytes)
    expect(api.calls.filter(x => x === 'GET ' + pathOf(id))).toHaveLength(1)
    await link(page, '工作台').click()
  }
  expect(api.calls.some(x => x.startsWith('POST'))).toBeFalsy()
  api.verify()
})

test('旧任务、跨任务链接、外部链接、参数混淆和待复核状态均不提供 Excel', async ({ page }) => {
  const links: Record<string, string | undefined> = {
    legacy: undefined, different: pathOf('other'), external: 'https://example.invalid' + pathOf('external'),
    duplicate: pathOf('duplicate') + '&format=json', wrong: '/api/tasks/wrong/report?format=md',
    nested: undefined, review: pathOf('review'),
  }
  const api = await backend(page, async (route, path) => {
    const id = path.split('/')[3]
    return route.fulfill({ json: { task_id: id, status: id === 'review' ? 'needs_review' : 'succeeded',
      request: { case_id: 'demo_01', mode: 'diagnose' }, excel_url: links[id],
      result: id === 'nested' ? { summary: '已完成规则诊断', excel_url: pathOf(id) } : undefined } })
  })
  for (const id of Object.keys(links)) {
    await recover(page, id)
    await expect(page.getByRole('link', { name: '查看报告', exact: true })).toBeVisible()
    await link(page, '治理报告').click()
    await expect(button(page, '下载 JSON')).toBeVisible()
    await expect(page.getByRole('button', { name: /下载.*Excel/ })).toHaveCount(0)
    await link(page, '工作台').click()
  }
  expect(api.calls.some(x => x.includes('/report?'))).toBeFalsy()
  api.verify()
})

test('Excel 错误响应不保存，重试和重复点击均不重新提交任务', async ({ page }) => {
  const responses = [
    { status: 404 }, { status: 409 }, { status: 503 }, { json: { detail: 'not ready' } },
    { contentType: 'text/html', body: '<html>error</html>' }, { contentType: mime, body: Buffer.alloc(0) },
  ]
  let release!: () => void
  const wait = new Promise<void>(resolve => { release = resolve })
  const downloads: string[] = []
  page.on('download', file => downloads.push(file.suggestedFilename()))
  const api = await backend(page, async (route, path) => {
    if (!path.endsWith('/report')) return route.fulfill({ json: { status: 'succeeded', excel_url: pathOf('retry'),
      request: { case_id: 'demo_01', mode: 'anomaly' } } })
    expect(route.request().headers().accept).toBe(mime)
    const response = responses.shift()
    if (response) return route.fulfill(response)
    await wait
    return route.fulfill({ contentType: mime + '; charset=binary', body: bytes })
  })
  await recover(page, 'retry')
  await expect(page.getByRole('link', { name: '查看报告', exact: true })).toBeVisible()
  await link(page, '治理报告').click()
  const excel = button(page, '下载异常检测 Excel')
  for (const hint of ['文件不存在', '没有可下载', '存储暂不可用', '有效的 Excel', '有效的 Excel', '文件格式异常']) {
    await excel.click()
    await expect(page.getByRole('alert')).toContainText(hint)
    await expect(excel).toBeEnabled()
  }
  expect(downloads).toEqual([])
  await excel.evaluate(node => {
    if (!(node instanceof HTMLButtonElement)) throw Error('Expected a download button')
    node.click()
    node.click()
  })
  await expect(excel).toBeDisabled()
  release()
  await expect.poll(() => downloads).toEqual(['DA-Agent-retry.xlsx'])
  expect(api.calls.filter(x => x.includes('/report?'))).toHaveLength(7)
  expect(api.calls.some(x => x.startsWith('POST'))).toBeFalsy()
  api.verify()
})

test('切换任务时取消正在下载的工作簿，不向旧任务沿用下载地址', async ({ page }) => {
  let release!: () => void
  const wait = new Promise<void>(resolve => { release = resolve })
  const saved: string[] = []
  page.on('download', file => saved.push(file.suggestedFilename()))
  const api = await backend(page, async (route, path) => {
    const id = path.split('/')[3]
    if (path.endsWith('/report')) {
      await wait
      return route.fulfill({ body: bytes, contentType: mime })
    }
    return route.fulfill({ json: { task_id: id, status: 'succeeded', request: { case_id: 'demo_01', mode: 'diagnose' },
      excel_url: id === 'ready' ? pathOf(id) : undefined } })
  })
  await recover(page, 'ready')
  const report = page.getByRole('link', { name: '查看报告', exact: true })
  await report.click()
  const excel = button(page, '下载诊断结果 Excel')
  const canceled = page.waitForEvent('requestfailed', req => req.url().endsWith(pathOf('ready')))
  await excel.click()
  await expect.poll(() => api.calls.includes('GET ' + pathOf('ready'))).toBeTruthy()
  await link(page, '工作台').click()
  release()
  await canceled
  await recover(page, 'legacy')
  await report.click()
  await expect(button(page, '下载 JSON')).toBeVisible()
  await expect(excel).toHaveCount(0)
  expect(saved).toEqual([])
  api.verify()
})

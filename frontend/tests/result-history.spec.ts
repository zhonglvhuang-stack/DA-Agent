import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { backend, button, recover } from './backend-fixtures'

const historyDialog = (page: Page) => page.getByRole('dialog', { name: '历史结果' })
const openHistory = async (page: Page) => {
  await button(page, '历史结果').click()
  return historyDialog(page)
}
const waitForSave = (page: Page) => page.getByText('已保存到历史结果', { exact: true }).waitFor()
const completion = {
  source: 'C', mode: 'real_completion', status: 'succeeded', method: '补全方案',
  imputed_cell_count: 2, imputed_cells: [
    { row_id: 0, column_name: '金额', predicted_value: 7.82 },
    { row_id: '001', column_name: '价格', predicted_value: 0 },
  ],
}
const details = {
  task_id: 'filled', status: 'succeeded', request: { case_id: 'demo_01', mode: 'completion', goal: 'PRIVATE_GOAL' },
  result: completion, api_key: 'PRIVATE_KEY', raw: 'PRIVATE_RAW', prompt: 'PRIVATE_PROMPT', excel_url: 'PRIVATE_URL',
}

test('预置历史按批导入，拒绝错源及待复核内容，重试时保留同编号记录，删除后不再下载', async ({ page, baseURL }) => {
  const api = await backend(page)
  const datasets = ['1', '2', '3'].map(n => 'ds_' + n.repeat(32))
  const record = (key: string) => ({
    id: key.repeat(32), kind: 'remote', savedAt: Date.now(), name: '本地副本 ' + key, mode: 'completion',
    target: { caseId: '', datasetId: datasets[1] }, summary: '补全 2 处',
    body: {
      task_id: key.repeat(32), status: 'succeeded', source: 'upload', profile: { file: 'A_data.csv', rows: 1258 },
      result: { ...structuredClone(completion), validation: {
        shape_preserved: true, observed_values_preserved: true, predictions_finite: true,
      } },
    },
  })
  let batch = 'a'
  let downloads = 0
  await page.route(url => url.origin === baseURL && url.pathname === '/', async route => {
    const response = await route.fetch()
    const tags = '<meta name="da-dca-samples" content="' + datasets.join(',') + '">' +
      '<meta name="da-history" content="/assets/da-history-' + batch.repeat(64) + '.json">'
    await route.fulfill({ response, body: (await response.text()).replace('</head>', tags + '</head>') })
  })
  await page.route('**/assets/da-history-*.json', route => {
    downloads++
    const records = batch === 'a' ? [record('a'), record('b')] :
      [{ ...record('a'), name: '不同的副本' }, record('c'), record('d')]
    if (downloads === 3) records[2].body.status = 'needs_review'
    if (downloads === 4) Object.assign(records[2].body.result.imputed_cells[0], { dataset_id: 'foreign' })
    return route.fulfill({ json: { backend: downloads === 2 ? 'other' : baseURL, records } })
  })
  await page.goto('/?history=1')
  const dialog = historyDialog(page)
  await expect(dialog.locator('.row')).toHaveCount(2)
  await button(page, '关闭历史结果').click()
  await expect(page).toHaveURL(baseURL + '/')
  batch = 'b'
  await page.reload()
  await openHistory(page)
  for (const attempt of [2, 3, 4]) {
    await expect(dialog.getByRole('alert')).toContainText('导入失败')
    await expect(dialog.locator('.row')).toHaveCount(2)
    expect(downloads).toBe(attempt)
    await button(page, '重试导入').click()
  }
  await expect(dialog.locator('.row')).toHaveCount(4)
  await expect(dialog).toContainText('本地副本 a')
  await expect(dialog).toContainText('本地副本 b')
  await expect(dialog).not.toContainText('不同的副本')
  page.once('dialog', confirmation => confirmation.accept())
  await button(page, '删除本地记录 ' + 'd'.repeat(32)).click()
  await expect(dialog.locator('.row')).toHaveCount(3)
  await page.reload()
  await openHistory(page)
  await expect(dialog.locator('.row')).toHaveCount(3)
  expect(downloads).toBe(5)
  expect(api.calls.filter(call => call.includes('/api/tasks'))).toEqual([])
  api.verify()
})

test('已在本机保存的旧记录若明细来源冲突，拒绝查看和导出，保留原记录', async ({ page }) => {
  const api = await backend(page, async route => route.fulfill({ json: details }))
  await recover(page, 'filled')
  await waitForSave(page)
  await page.evaluate(() => new Promise<void>((resolve, reject) => {
    const open = indexedDB.open('da-agent-results')
    open.onerror = () => reject(open.error)
    open.onsuccess = () => {
      const db = open.result
      const tx = db.transaction('results', 'readwrite')
      tx.oncomplete = () => { db.close(); resolve() }
      tx.onabort = () => { db.close(); reject(tx.error) }
      const request = tx.objectStore('results').openCursor()
      request.onsuccess = () => {
        const cursor = request.result!
        const record = cursor.value
        record.body.result.imputed_cells[0].task_id = 'foreign'
        cursor.update(record)
      }
    }
  }))
  const dialog = await openHistory(page)
  await dialog.locator('.open').click()
  await expect(dialog.getByRole('alert')).toContainText('历史明细与所选任务来源不一致')
  await expect(button(page, '导出 JSON')).toHaveCount(0)
  await button(page, '刷新列表').click()
  await expect(dialog.locator('.row')).toHaveCount(1)
  api.verify()
})

test('不同任务独立持久化，同一编号重查去重，切换案例、重开页面后离线筛选和导出', async ({ page, baseURL }) => {
  const api = await backend(page, async (route, path, verb) => {
    expect(verb).toBe('GET')
    const id = path.split('/')[3]
    const response = id === 'filled' ? details : {
      task_id: id, status: 'succeeded', request: { case_id: 'demo_01', mode: 'anomaly' },
      anomaly: { field: '金额', points: [{ row_id: 'A01', score: 0.92, is_anomaly: true }] },
    }
    return route.fulfill({ json: path.endsWith('/result') ? response : { status: 'succeeded' } })
  })
  for (const id of ['filled', 'flagged', 'filled']) {
    await recover(page, id)
    await waitForSave(page)
  }
  await page.locator('#online-case').selectOption('demo_02')
  await expect(page.getByRole('region', { name: '补全明细' })).toHaveCount(0)
  const other = await page.context().newPage()
  const requests: string[] = []
  await other.route('**/*', route => {
    const path = new URL(route.request().url()).pathname
    if (path === '/health' || path.startsWith('/api/')) {
      requests.push(path)
      return route.abort()
    }
    return route.continue()
  })
  await other.goto(baseURL!)
  await button(other, '后端联调').click()
  await expect(other.getByText('暂时无法连接后端')).toBeVisible()
  const dialog = await openHistory(other)
  await expect(dialog.locator('.row')).toHaveCount(2)
  await expect(dialog.locator('.row').first()).toContainText('flagged')
  await dialog.getByLabel('历史任务类型').selectOption('completion')
  await expect(dialog.locator('.row')).toHaveCount(1)
  await dialog.getByRole('button', { name: /缺失补全.*filled/ }).click()
  const rows = dialog.getByRole('table', { name: '逐格补全明细' }).locator('tbody tr')
  await expect(rows).toHaveCount(2)
  await expect(rows.last().locator('td')).toHaveText(['001', '价格', '缺失', '0'])
  const pending = other.waitForEvent('download')
  await button(other, '导出 JSON').click()
  const file = await pending
  const json = await readFile(await file.path(), 'utf8')
  expect(json).not.toContain('PRIVATE_')
  expect(JSON.parse(json)).toMatchObject({ id: 'filled', target: { caseId: 'demo_01' }, body: { result: completion } })
  await button(other, '返回列表').click()
  await dialog.getByLabel('历史任务类型').selectOption('')
  await dialog.getByLabel('搜索历史结果').fill('flagged')
  await dialog.locator('.open').click()
  await expect(dialog.getByRole('img', { name: /^字段异常行数/ })).toBeVisible()
  await expect(dialog).toContainText('A01')
  expect(requests.filter(path => path.startsWith('/api/tasks'))).toEqual([])
  await other.close()
  api.verify()
})

test('任务未通过验证、待复核和错源时不保存，存储不可用时结果仍可读且支持重试', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    const id = path.split('/')[3]
    const state = id === 'review' ? 'needs_review' : 'succeeded'
    return route.fulfill({ json: path.endsWith('/result') ? {
      task_id: id, status: state, case_id: id === 'wrong' ? 'demo_02' : 'demo_01',
      result: { ...completion, validation: { predictions_finite: id !== 'failed' } },
    } : { status: state } })
  })
  for (const id of ['review', 'failed', 'wrong']) {
    await recover(page, id)
    await expect(page.locator('.job')).toContainText(id === 'review' ? '待复核' : id === 'failed' ? '未成功' : '不一致')
  }
  const dialog = await openHistory(page)
  await expect(dialog).toContainText('暂无已保存结果')
  await button(page, '关闭历史结果').click()
  const storage = await page.evaluateHandle(() => window.indexedDB)
  await page.evaluate(() => { Object.defineProperty(window, 'indexedDB', { configurable: true, value: undefined }) })
  await recover(page, 'saved-after-retry')
  await expect(page.getByRole('alert')).toContainText('未能保存到浏览器')
  await expect(page.getByRole('table', { name: '逐格补全明细' })).toBeVisible()
  await page.evaluate(value => { Object.defineProperty(window, 'indexedDB', { configurable: true, value }) }, storage)
  await storage.dispose()
  await button(page, '重试保存').click()
  await waitForSave(page)
  await openHistory(page)
  await expect(dialog.locator('.row')).toHaveCount(1)
  await expect(dialog).toContainText('saved-after-retry')
  api.verify()
})

test('超过十次任务仍可翻页回看，删除当前本地记录后刷新不会自动存回', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    const id = path.split('/')[3]
    return route.fulfill({ json: { status: 'succeeded', task_id: id, case_id: 'demo_01',
      ...(path.endsWith('/result') && { result: completion }) } })
  })
  for (let i = 0; i < 11; i++) {
    await recover(page, 'row-' + i)
    await waitForSave(page)
  }
  const dialog = await openHistory(page)
  await expect(dialog).toContainText('11 条结果')
  await dialog.getByRole('button', { name: '下一页' }).click()
  await expect(dialog.locator('.row')).toHaveCount(3)
  await expect(dialog.locator('.row').last()).toContainText('row-0')
  await dialog.getByRole('button', { name: '上一页' }).click()
  page.once('dialog', confirmation => confirmation.accept())
  await button(page, '删除本地记录 row-10').click()
  await expect(dialog).toContainText('10 条结果')
  await page.reload()
  await expect(page.getByText('后端已连接', { exact: true })).toBeVisible()
  await openHistory(page)
  await expect(dialog).toContainText('10 条结果')
  await expect(dialog).not.toContainText('row-10')
  api.verify()
})

test('合成预演只在执行完成后保存，刷新后可直接回看，删除需确认', async ({ page }) => {
  await page.goto('/')
  await button(page, '开始数据治理').click()
  await waitForSave(page)
  await page.reload()
  const dialog = await openHistory(page)
  await expect(dialog.locator('.row')).toHaveCount(1)
  await dialog.locator('.open').click()
  await expect(dialog.getByRole('table', { name: '样例补全前后对比' })).toBeVisible()
  await expect(dialog.getByRole('table', { name: '异常数据明细' })).toBeVisible()
  await button(page, '返回列表').click()
  const remove = dialog.getByRole('button', { name: /^删除本地记录/ })
  page.once('dialog', confirmation => confirmation.dismiss())
  await remove.click()
  await expect(remove).toHaveCount(1)
  page.once('dialog', confirmation => confirmation.accept())
  await remove.click()
  await expect(dialog).toContainText('暂无已保存结果')
})

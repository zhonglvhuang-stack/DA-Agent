import { expect, test, type Locator, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { backend, button, recover } from './backend-fixtures'
import { reviewBucket, reviewable, validReview } from '../src/utils/manualReview'
import { anomalyData } from '../src/utils/anomalies'

const profile = { file: 'sample.csv', rows: 4 }
const predictions = [
  { row_id: '01', score: 1.4, predicted_label: 1 },
  { row_id: 1, score: 0.3, predicted_label: 0 },
  { row_id: 2, score: 0.1, predicted_label: 0 },
  { row_id: 0, score: 0, predicted_label: 0 },
]
const high = { row_id: '01', priority: 'high', anomaly_type: 'iqr', actual_value: 0, column: 'x',
  additional_evidence: [{ anomaly_type: 'mad', column: 'other', actual_value: 3 }] }
const ordinary = { row_id: 1, priority: 'review', anomaly_type: 'mad', actual_value: 3, column: 'x' }
const split = {
  status: 'succeeded', verified: true, predictions, anomalies: [high], review_candidates: [ordinary],
  missing_values: [{ row_id: '01', column: 'y' }, { row_id: 2, column: 'x' }],
  summary: { total_rows: 4, anomaly_count: 1, statistical_review_count: 1, missing_rows: 2,
    missing_cells: 2, missing_only_count: 1, missing_and_anomaly_count: 1, missing_and_review_count: 0, unflagged_count: 1 },
}
const legacy = { status: 'succeeded', verified: true, source: 'D', predictions, issues: [high, ordinary],
  summary: { total_rows: 4, review_count: 2, alert_count: 1 } }

function panel(root: Locator | Page, name = '算法检测结果') {
  const region = root.getByRole('region', { name, exact: true })
  const progress = region.getByRole('region', { name: '人工复核进度' })
  const rows = region.getByRole('table', { name: '异常数据明细' }).locator('tbody tr')
  const dialog = region.getByRole('dialog')
  const form = dialog.getByRole('region', { name: '人工复核', exact: true })
  return { region, progress, rows, dialog, form,
    open: (index = 0) => rows.nth(index).getByText('查看详情').click(),
    click: (text: string) => form.getByRole('button', { name: text, exact: true }).click(),
    close: () => dialog.getByRole('button', { name: '关闭记录详情' }).click(),
    filter: region.getByLabel('人工复核状态'), scope: region.getByLabel('记录范围') }
}
async function remote(page: Page, id = 'split-review', result: object = split, extra = {}) {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result')
    ? { status: 'succeeded', profile, result, ...extra } : { status: 'succeeded' } }))
  await recover(page, id)
  await page.getByText('已保存到历史结果', { exact: true }).waitFor()
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await button(page,'异常数据').click()
  return { api, ...panel(page) }
}
async function download(page: Page, action: Locator) {
  const pending = page.waitForEvent('download')
  await action.click()
  const file = await pending
  return readFile(await file.path(), 'utf8')
}
async function reopen(page: Page) {
  await page.evaluate(() => {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith('da-task:')) sessionStorage.removeItem(key)
  })
  await page.reload()
  await button(page, '历史结果').click()
  const history = page.locator('.history-dialog')
  await history.locator('.open').first().click()
  return history
}

test('新版复核按行去重，筛选后保存并继续，确认与暂缓分开，原判和归档 JSON 不变', async ({ page }) => {
  const view = await remote(page)
  const { progress, scope, filter, open, dialog, form, click, close, rows, api } = view
  await expect(progress).toContainText('已判定 0 / 2')
  await scope.selectOption('alerts')
  await filter.selectOption('pending')
  await expect(rows).toHaveCount(2)
  await open()
  await dialog.getByRole('button', { name: /other · MAD/ }).click()
  await dialog.getByText('去复核').click()
  await click('确认异常')
  await form.getByLabel('复核备注').fill('=1+2,"原始台账"')
  await click('保存并继续')
  await expect(dialog).toContainText('row_id 1')
  await expect(form.getByLabel('复核备注')).toHaveValue('')
  await click('暂缓判断')
  await click('保存复核')
  await expect(form).toContainText('已保存到本机')
  await close()
  await expect(progress).toContainText('已判定 1 / 2')
  await expect(progress).toContainText('暂缓判断 1')
  await expect(view.region).toContainText('没有符合条件的记录。')
  await filter.selectOption('confirmed')
  await expect(rows).toHaveCount(1)
  await expect(rows).toContainText('row_id 01')
  await expect(rows).toContainText('预测异常')
  await expect(view.region.getByLabel('异常数据概览').locator('b')).toHaveText(['4','1','1','1','1'])
  const json = JSON.parse(await download(page, progress.getByText('导出复核 JSON')))
  expect(json).toMatchObject({ task_id: 'split-review', summary: { total: 2, decided: 1, deferred: 1, pending: 0 } })
  expect(json.reviews.map((r: { id: string }) => r.id)).toEqual(['01','1'])
  expect(json.reviews[0]).toMatchObject({ file: profile.file, detection: '预测异常', conclusion: '确认异常', note: '=1+2,"原始台账"' })
  const csv = await download(page, progress.getByText('导出复核 CSV'))
  expect(csv).toContain("\"'=1+2,\"\"原始台账\"\"\"")
  expect(csv).toContain("\"'01\"")
  await filter.selectOption('')
  for (const s of ['onlyMissing','unflagged']) {
    await scope.selectOption(s)
    await open()
    await expect(dialog).toBeVisible()
    await expect(form).toHaveCount(0)
    await close()
  }
  const calls = () => api.calls.filter(item => item.includes('/api/tasks/')).length
  const before = calls()
  const history = await reopen(page)
  const saved = panel(history)
  await expect(saved.progress).toContainText('已判定 1 / 2')
  await saved.open()
  await expect(saved.form.getByLabel('复核备注')).toHaveValue('=1+2,"原始台账"')
  await saved.close()
  const original = await download(page, history.getByText('导出 JSON', { exact: true }))
  expect(original).not.toContain('原始台账')
  expect(JSON.parse(original).body.result.predictions).toEqual(predictions)
  expect(calls()).toBe(before)
  api.verify()
})

test('旧版编辑与撤销，草稿拦截关闭和切换；历史与当前视图同步，删除后同编号不复用结论', async ({ page }) => {
  const view = await remote(page,'old-review',legacy)
  await view.open()
  await view.click('确认正常')
  const note = view.form.getByLabel('复核备注')
  await note.fill('不是错误')
  await note.press('ArrowRight')
  await expect(view.dialog).toContainText('row_id 01')
  page.once('dialog', d => d.dismiss())
  await page.keyboard.press('Escape')
  await expect(view.dialog).toBeVisible()
  page.once('dialog', d => d.dismiss())
  await view.dialog.getByRole('button',{name:'下一条',exact:true}).click()
  await expect(note).toHaveValue('不是错误')
  await view.click('保存复核')
  await expect(view.form).toContainText('已保存到本机')
  await view.close()
  await expect(view.rows.first()).toContainText('优先核查')
  await expect(view.rows.first()).toContainText('确认正常')
  await button(page,'历史结果').click()
  const history = page.locator('.history-dialog')
  await history.locator('.open').click()
  const saved = panel(history)
  await saved.open()
  await expect(saved.form.getByLabel('复核备注')).toHaveValue('不是错误')
  await saved.click('确认异常')
  await saved.click('保存复核')
  await expect(saved.form).toContainText('已保存到本机')
  await saved.close()
  await button(page,'关闭历史结果').click()
  await expect(view.rows.first()).toContainText('确认异常')
  await view.open()
  page.once('dialog', d => d.accept())
  await view.click('撤销复核')
  await expect(view.form).toContainText('已撤销复核')
  await expect(note).toHaveValue('')
  await view.click('暂缓判断')
  await view.click('保存复核')
  await expect(view.form).toContainText('已保存到本机')
  await view.close()
  await button(page,'历史结果').click()
  page.once('dialog', d => d.accept())
  await button(page,'删除本地记录 old-review').click()
  await expect(history.locator('.row')).toHaveCount(0)
  await button(page,'关闭历史结果').click()
  await page.getByRole('link',{name:'工作台',exact:true}).click()
  await recover(page, 'old-review')
  await page.getByRole('link',{name:'查看任务结果'}).click()
  await button(page,'异常数据').click()
  await expect(view.progress).toContainText('未复核 2')
  view.api.verify()
})

test('同任务规则和算法复核相互独立，保存失败保留输入', async ({ page }) => {
  const view = await remote(page,'separate',legacy,{ candidate_issues: [
    { evidence: { file: profile.file, issue: 'iqr_outlier', row_id: '01', field: 'x', count: 1 } },
  ] })
  const rule = panel(page,'IQR 记录定位')
  await expect(rule.progress).toContainText('未复核 1')
  await rule.open()
  await rule.click('确认正常')
  await rule.form.getByLabel('复核备注').fill('仅用于规则')
  const storage = await page.evaluateHandle(() => indexedDB)
  await page.evaluate(() => Object.defineProperty(window,'indexedDB',{ configurable:true, value:undefined }))
  await rule.click('保存复核')
  await expect(rule.form.getByRole('alert')).toContainText('复核未保存')
  await expect(rule.form.getByLabel('复核备注')).toHaveValue('仅用于规则')
  await page.evaluate(value => { Object.defineProperty(window,'indexedDB',{ configurable:true, value }) }, storage)
  await rule.click('保存复核')
  await expect(rule.form).toContainText('已保存到本机')
  await rule.close()
  await expect(rule.progress).toContainText('已判定 1 / 1')
  await expect(view.progress).toContainText('未复核 2')
  await view.open()
  await expect(view.form.getByLabel('复核备注')).toHaveValue('')
  await view.close()
  view.api.verify()
})

test('多标签页对同一行的过期修改不会静默覆盖先保存的结论', async ({ page, context }) => {
  const first = await remote(page)
  const other = await context.newPage()
  const second = await remote(other)
  await first.open()
  await second.open()
  await first.click('确认异常')
  await second.click('确认正常')
  await first.click('保存复核')
  await expect(first.form).toContainText('已保存到本机')
  await second.click('保存复核')
  await expect(second.form.getByRole('alert')).toContainText('其他页面')
  await second.click('放弃草稿，载入最新结论')
  await expect(second.form.getByText('确认异常', { exact: true })).toHaveAttribute('aria-pressed','true')
  await second.click('确认正常')
  await second.click('保存复核')
  await expect(second.form).toContainText('已保存到本机')
  await first.close()
  const latest = JSON.parse(await download(page, first.progress.getByText('导出复核 JSON')))
  expect(latest.reviews[0].decision).toBe('normal')
  first.api.verify()
  second.api.verify()
})

test('复核记录的值与存储行标识不一致时阻止展示和导出，历史原件仍可查看', async ({ page }) => {
  const view = await remote(page)
  await view.open()
  await view.click('确认异常')
  await view.form.getByLabel('复核备注').fill('FOREIGN_NOTE')
  await view.click('保存复核')
  await expect(view.form).toContainText('已保存到本机')
  await view.close()
  await page.evaluate(() => new Promise<void>((resolve,reject) => {
    const open = indexedDB.open('da-agent-results')
    open.onerror = () => reject(open.error)
    open.onsuccess = () => {
      const db = open.result
      const tx = db.transaction('results','readwrite')
      tx.oncomplete = () => { db.close(); resolve() }
      tx.onabort = () => { db.close(); reject(tx.error) }
      const request = tx.objectStore('results').openCursor()
      request.onsuccess = () => {
        const cursor = request.result
        if (!cursor) return
        if (Array.isArray(cursor.key) && cursor.key[0] === 'manual-v1') {
          cursor.update({ ...cursor.value, key: JSON.stringify(['sample.csv',false,'1']) })
        } else cursor.continue()
      }
    }
  }))
  const history = await reopen(page)
  const saved = panel(history)
  await expect(saved.progress.getByRole('alert')).toContainText('无法读取本地复核')
  await expect(saved.progress.getByText('导出复核 JSON')).toHaveCount(0)
  await saved.open()
  await expect(saved.dialog).toContainText('row_id 01')
  await expect(saved.form).toHaveCount(0)
  await expect(saved.dialog).not.toContainText('FOREIGN_NOTE')
  view.api.verify()
})

test('合成预演保留每次执行身份，窄屏可复核，刷新后历史回看且新运行无旧备注', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 760 })
  await page.goto('/')
  await button(page,'开始数据治理').click()
  await page.getByText('已保存到历史结果', { exact: true }).waitFor()
  await page.getByRole('link',{name:'查看异常数据'}).click()
  const view = panel(page,'异常记录分析')
  await view.open()
  await view.dialog.getByText('去复核').click()
  await view.click('确认异常')
  await view.form.getByLabel('复核备注').fill('预演甲')
  await view.click('保存复核')
  await expect(view.form).toContainText('已保存到本机')
  expect(await view.dialog.locator('.body').evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
  await view.close()
  const saved = panel(await reopen(page),'异常记录分析')
  await expect(saved.progress).toContainText('已判定 1 / 2')
  await saved.open()
  await expect(saved.form.getByLabel('复核备注')).toHaveValue('预演甲')
  await saved.close()
  await button(page,'关闭历史结果').click()
  await page.goto('/')
  await button(page,'开始数据治理').click()
  await page.getByRole('link',{name:'查看异常数据'}).click()
  await expect(view.progress).toContainText('未复核 2')
})

test('任务来源、文件、工作表、行定位类型、检测方法及前导零均参与隔离', () => {
  const target = { caseId: '', datasetId: 'demo', sheetIndex: 0 }
  const keys = [reviewBucket(target,'D',0), reviewBucket(target,'D',1), reviewBucket(target,'IQR',0),
    reviewBucket({...target, sheetIndex:1},'D',0), reviewBucket({...target,datasetId:'other'},'D',0),
    reviewBucket(target,'D',0,'LOF'), reviewBucket(target,'D',0,'IQR')]
  expect(new Set(keys).size).toBe(keys.length)
  const { rows } = anomalyData({ records: [], issues: [{ id:'', title:'', kind:'异常', severity:'高',
    locations: ['a','b'].flatMap(file => [true,false].map(line => ({
      file, fields:['x'], ids: line ? [] : ['1','01'], lines: line ? ['1'] : [], suggestions:[], basis:[],
    }))) }] })
  expect(new Set(rows.map(r => r.key)).size).toBe(6)
  expect(reviewable({ ...rows[0], conflict: true })).toBe(false)
  expect(validReview({key:'x', decision:'other', note:'', updatedAt:1})).toBe(false)
})

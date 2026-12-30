import { test, expect, type Page } from '@playwright/test'
import { backend, button, cases, link, recover, submit } from './backend-fixtures'

const current = (page: Page) => page.getByRole('link', { name: '查看任务结果', exact: true })

test('换案例立即清空旧证据、任务和报告，同案例刷新保留结果，历史可按原案例恢复', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    if (path === '/api/tasks') return route.fulfill({ status: 202, json: { task_id: 'first-job' } })
    const body = { task_id: 'first-job', status: 'succeeded', case_id: 'demo_01' }
    return route.fulfill({ json: path.endsWith('/result') ? { ...body, issues: [{ file: 'first.csv' }] } : body })
  })
  await button(page, '填入示例').click()
  await submit(page)
  await current(page).click()
  await expect(page.getByRole('table', { name: '问题清单' })).toContainText('first.csv')
  await link(page, '工作台').click()
  await button(page, '刷新目录').click()
  await expect(page.locator('#online-case')).toBeEnabled()
  await expect(current(page)).toBeVisible()
  await page.locator('#online-case').selectOption('demo_02')
  await expect(current(page)).toHaveCount(0)
  await expect(page.getByText('first-job', { exact: true })).toHaveCount(0)
  for (const item of ['智能诊断', '治理报告']) {
    await link(page, item).click()
    await expect(page.getByText(/尚未选择后端任务/)).toBeVisible()
    await expect(page.locator('main')).not.toContainText('first.csv')
    await expect(button(page, '下载 JSON')).toHaveCount(0)
    await expect(button(page, '下载 Markdown')).toHaveCount(0)
  }
  await link(page, '工作台').click()
  await recover(page, 'first-job')
  await expect(page.getByRole('alert')).toContainText('属于其他案例')
  expect(api.calls.filter(call => call.endsWith('/first-job/result'))).toHaveLength(1)
  await page.locator('#online-case').selectOption('demo_01')
  await expect(current(page)).toHaveCount(0)
  await page.getByText('按任务编号查询', { exact: true }).click()
  await page.getByRole('button', { name: /first-job/ }).click()
  await expect(current(page)).toBeVisible()
  await button(page, '重置').click()
  await expect(current(page)).toHaveCount(0)
  expect(api.calls.filter(call => call.startsWith('POST'))).toHaveLength(1)
  api.verify()
})

test('暂停查询并切换案例后迟到的结果无效，刷新目录移除当前案例也清空任务', async ({ page }) => {
  let release!: () => void
  const waiting = new Promise<void>(resolve => { release = resolve })
  const api = await backend(page, async (route, path) => {
    if (path.endsWith('/slow/result')) await waiting
    return route.fulfill({ json: { status: 'succeeded', issues: [{ reason: '旧任务明细' }] } })
  })
  await recover(page, 'slow')
  await expect.poll(() => api.calls.includes('GET /api/tasks/slow/result')).toBe(true)
  await button(page, '暂停查询').click()
  await page.locator('#online-case').selectOption('demo_02')
  release()
  await expect(button(page, '继续查询')).toHaveCount(0)
  await expect(page.getByLabel('任务编号', { exact: true })).toHaveValue('')
  await recover(page, 'second')
  await expect(current(page)).toBeVisible()
  await page.route('**/api/cases', route => route.fulfill({ json: [cases[0]] }))
  await button(page, '刷新目录').click()
  await expect(page.getByText(/原案例已不可用/)).toBeVisible()
  await expect(current(page)).toHaveCount(0)
  await link(page, '智能诊断').click()
  await expect(page.locator('main')).not.toContainText('旧任务明细')
  api.verify()
})

test('按编号恢复时检查进度与结果里的案例编号，禁止加载其他案例', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    if (path.endsWith('/result')) return route.fulfill({ json: { data: { result: {
      case_id: 'demo_02', issues: [{ description: '别的案例的记录' }],
    } } } })
    return route.fulfill({ json: { status: 'completed', case_id: path.endsWith('/progress') ? 'demo_02' : 'demo_01' } })
  })
  for (const id of ['progress', 'mismatch']) {
    await recover(page, id)
    await expect(page.getByRole('alert')).toContainText('任务与当前案例不一致')
    await expect(current(page)).toHaveCount(0)
    await expect(page.getByText('任务完成', { exact: true })).toHaveCount(0)
    await link(page, '治理报告').click()
    await expect(page.locator('main')).not.toContainText('别的案例的记录')
    await expect(button(page, '下载 JSON')).toHaveCount(0)
    await link(page, '工作台').click()
  }
  expect(api.calls).not.toContain('GET /api/tasks/progress/result')
  api.verify()
})

test('进度或结果明确验证失败，优先于成功状态，隐藏处理结果并禁止下载', async ({ page }) => {
  const verification = { passed: false, reason: '原始行映射不一致' }
  const api = await backend(page, async (route, path) => {
    if (!path.endsWith('/result')) return route.fulfill({ json: {
      status: 'succeeded', message: '处理成功', verification: path.endsWith('/early') ? verification : undefined,
    } })
    return route.fulfill({ json: { status: 'succeeded', result: {
      verification: path.endsWith('/late/result') ? verification : { passed: true },
      verification_status: path.endsWith('/flag/result') ? 'failed' : undefined,
      reason: path.endsWith('/flag/result') ? verification.reason : undefined,
      metrics: { mae: 29.21 }, completion: { method: '未验证算法' }, report: '不可信报告',
    } } })
  })
  for (const id of ['late', 'early', 'flag']) {
    await recover(page, id)
    await expect(current(page)).toBeVisible()
    await expect(page.getByText('任务失败', { exact: true })).toBeVisible()
    await expect(page.locator('main')).toContainText('原始行映射不一致')
    await expect(page.locator('main')).not.toContainText('处理成功')
    await expect(page.getByRole('link', { name: '查看报告' })).toHaveCount(0)
    for (const item of ['智能诊断', '算法实验', '实验评测', '治理报告']) {
      await link(page, item).click()
      await expect(page.getByRole('heading', { name: item, exact: true })).toBeVisible()
      await expect(page.locator('main')).not.toContainText(/29\.21|未验证算法|不可信报告|查看任务结果字段/)
    }
    await expect(button(page, '下载 JSON')).toHaveCount(0)
    await expect(button(page, '下载 Markdown')).toHaveCount(0)
    await link(page, '工作台').click()
  }
  expect(api.calls.some(call => call.includes('/report'))).toBe(false)
  api.verify()
})

test('待复核保留定位问题所需的文件、字段、行号和统计证据，过滤未验证输出及私有字段', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    if (!path.endsWith('/result')) return route.fulfill({ json: { status: 'succeeded' } })
    return route.fulfill({ json: { status: 'succeeded', result: {
      status: 'needs_review', reason: '请核对字段单位',
      issues: [{ issue_type: '缺失', field: 'grade', evidence: { file: 'scores.csv', row_ids: [0, 18], missing_count: 2,
        raw: '隐藏原件', metrics: { f1: '隐藏分数' }, token: '隐藏令牌' }, processed_data: '隐藏副本' }],
      evidence: [{ file: 'table.csv', column: 'amount', row_id: 'line-36', tool_output: '隐藏输出' }],
      metrics: { mae: '隐藏误差' }, preview: '隐藏表格', raw: '隐藏数据', api_key: '隐藏密钥',
    } } })
  })
  await recover(page, 'review-evidence')
  await current(page).click()
  const main = page.locator('main')
  await expect(main).toContainText('请核对字段单位')
  const issues = page.getByRole('table', { name: '问题清单' })
  for (const text of ['缺失', 'grade', 'scores.csv', '原行标识', '0、18', '缺失数']) await expect(issues).toContainText(text)
  const evidence = page.getByRole('table', { name: '诊断证据' })
  for (const text of ['table.csv', 'amount', 'line-36']) await expect(evidence).toContainText(text)
  await expect(main).not.toContainText(/隐藏|查看任务结果字段/)
  await page.setViewportSize({ width: 360, height: 780 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  expect(await issues.evaluate(table => table.scrollWidth <= table.parentElement!.clientWidth)).toBe(true)
  api.verify()
})

test('验证器要求复核时展示嵌套的原因与诊断证据，进度和结果中的效果分数都不可见', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    if (!path.endsWith('/result')) return route.fulfill({ json: { status: 'completed', message: 'F1 = 0.976' } })
    return route.fulfill({ json: { status: 'completed', data: {
      verification: { status: 'needs_review', reason: '请确认重复行的统计范围' },
      diagnosis: { issues: [{ type: '重复', evidence: { file: 'users.csv', row_id: 0, raw: '不可导出' } }] },
      preview: '不可导出', metrics: { precision: 0.976 },
    } } })
  })
  await recover(page, 'review-diagnosis')
  await current(page).click()
  await expect(page.getByText('待复核', { exact: true })).toBeVisible()
  await expect(page.locator('main')).toContainText('请确认重复行的统计范围')
  await expect(page.getByRole('table', { name: '问题清单' })).toContainText('users.csv')
  await expect(page.locator('main')).not.toContainText(/不可导出|0\.976|查看任务结果字段/)
  api.verify()
})

test('无标签或未声明真值时去掉检测效果指标，保留异常分数和补全误差，有真值时正常显示', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    if (!path.endsWith('/result')) return route.fulfill({ json: { status: 'succeeded' } })
    return route.fulfill({ json: {
      has_ground_truth: path.endsWith('/unknown/result') ? undefined : path.endsWith('/labeled/result'),
      result: { metrics: { f1: 0.957, precision: 0.928, recall: 0.934, rmse: 2.47 },
        comparison: [{ method: 'IForest', F1_score: 0.946 }], anomalies: [{ row_id: 'row17', score: 9.81 }] },
    } })
  })
  for (const id of ['unlabeled', 'unknown', 'labeled']) {
    await recover(page, id)
    await current(page).click()
    await page.getByText('查看任务结果字段').click()
    const main = page.locator('main')
    const invalid = /0\.957|0\.928|0\.934|0\.946/
    if (id !== 'labeled') await expect(main).not.toContainText(invalid)
    await link(page, '算法实验').click()
    await expect(main).toContainText('9.81')
    await link(page, '实验评测').click()
    await expect(main).toContainText('2.47')
    await expect(main).toContainText('IForest')
    if (id === 'labeled') {
      for (const metric of ['0.957', '0.928', '0.934', '0.946']) await expect(main).toContainText(metric)
    } else {
      await expect(main).not.toContainText(invalid)
      await expect(main).toContainText('真值')
    }
    await link(page, '工作台').click()
  }
  api.verify()
})

test('进度声明没有真值，结果中的标签、列表和文本不能重新放出检测指标', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    if (!path.endsWith('/result')) return route.fulfill({ json: {
      status: 'succeeded', has_ground_truth: false, message: 'F1 = 0.947',
    } })
    return route.fulfill({ json: { data: { has_ground_truth: true,
      metrics: [{ metric: 'Recall', value: 0.934 }, { F1: 0.947 }],
      warnings: ['精确率为 95%', '请检查原始记录'], anomalies: [{ row_id: 'row-8', score: 0.88 }],
    } } })
  })
  await recover(page, 'no-labels')
  await current(page).click()
  await page.getByText('查看任务结果字段').click()
  const main = page.locator('main')
  await expect(main).toContainText('请检查原始记录')
  await expect(main).toContainText('row-8')
  await expect(main).not.toContainText(/0\.947|0\.934|95%/)
  await link(page, '实验评测').click()
  await expect(main).toContainText('真值')
  await expect(page.getByRole('heading', { name: '评测指标', exact: true })).toHaveCount(0)
  await page.getByRole('link', { name: '查看异常记录' }).click()
  await expect(page.getByRole('table', { name: '异常记录' })).toContainText('row-8')
  api.verify()
})

test('空结果信封不可下载，重新查询后恢复任务，评测失败不会改变运行状态', async ({ page }) => {
  let ready = false
  const api = await backend(page, async (route, path) => {
    const result = ready ? { verification: { status: 'passed' }, evaluator: { status: 'failed' },
      evaluation: { reference_answer: 'DO-NOT-DISPLAY', mae: 0.3 } } : {}
    return route.fulfill({ json: { status: 'completed', task_id: 'empty-task', ...(path.endsWith('/result') ? { result } : {}) } })
  })
  await recover(page, 'empty-task')
  await expect(page.getByRole('alert')).toContainText('结果尚未就绪')
  await expect(page.getByRole('link', { name: '查看报告' })).toHaveCount(0)
  ready = true
  await button(page, '重新查询').click()
  await expect(current(page)).toBeVisible()
  await link(page, '实验评测').click()
  await expect(page.locator('main')).toContainText('任务完成')
  await expect(page.locator('main')).not.toContainText(/任务失败|DO-NOT-DISPLAY/)
  api.verify()
})

test('补全只开放三档缺失比例，非法输入不能确认或提交', async ({ page }) => {
  const payloads: unknown[] = []
  const api = await backend(page, async (route, path) => {
    if (path === '/api/tasks') {
      payloads.push(route.request().postDataJSON().params)
      return route.fulfill({ status: 202, json: { task_id: 'rate-' + payloads.length } })
    }
    return route.fulfill({ json: { status: 'succeeded' } })
  })
  async function setup() {
    await link(page, '算法实验').click()
    await page.locator('summary').filter({ hasText: '单项实验' }).click()
    await page.getByRole('radio', { name: '缺失补全' }).check()
    await page.getByLabel('实验目标').fill('验证遮蔽率')
  }
  await setup()
  const rate = page.getByLabel('缺失比例')
  await expect(rate.locator('option')).toHaveText(['10%', '20%', '30%'])
  await rate.evaluate((select: HTMLSelectElement) => select.add(new Option('75%', '0.75')))
  await rate.selectOption('0.75')
  await button(page, '开始单项实验').click()
  await expect(page.getByRole('alert')).toContainText('10%、20% 或 30%')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(payloads).toEqual([])
  for (const value of ['0.1', '0.2', '0.3']) {
    if (value !== '0.1') await setup()
    await rate.selectOption(value)
    await page.getByLabel('随机种子').fill('0')
    await button(page, '开始单项实验').click()
    await button(page, '确认提交').click()
    await expect(current(page)).toBeVisible()
  }
  expect(payloads).toEqual([0.1, 0.2, 0.3].map(missing_rate => ({ missing_rate, seed: 0 })))
  api.verify()
})

test('任务允许下载时仍核对文件的案例和验证结论，拦截无真值指标，允许纯诊断说明', async ({ page }) => {
  const reports = [
    { json: { case_id: 'demo_02', task_id: 'audit' } },
    { json: { task_id: 'audit', result: { verification: { passed: false } } } },
    { json: { task_id: 'audit', metrics: { f1: 0.834 } } },
    { contentType: 'text/markdown', body: '# 评测\n\n| 方法 | F1 |\n| --- | --- |\n| 统计 | 0.834 |' },
    { contentType: 'text/markdown', body: '# 评测\n\n**召回率**：90%' },
    { json: { status: 'needs_review', processed_data: ['未验证数据'] } },
    { json: { status: 'needs_review', report: { issues: [{ evidence: { raw: '未验证原件' } }] } } },
    { json: { status: 'needs_review', request: { mode: 'diagnose', params: { token: '不允许导出' } } } },
    { json: { status: 'needs_review', request: { mode: 'diagnose', params: {} }, report: { params: {} } } },
    { json: { status: 'needs_review', request: { mode: 'diagnose', params: {} }, processed_data: ['未核验'] } },
    { json: { task_id: 'review-only', status: 'needs_review', reason: '请核对单位' } },
  ]
  const api = await backend(page, async (route, path) => {
    if (path.endsWith('/report')) return route.fulfill(reports.shift()!)
    return route.fulfill({ json: { status: path.includes('review-only') ? 'needs_review' : 'succeeded',
      case_id: 'demo_01', has_ground_truth: false } })
  })
  const files: string[] = []
  page.on('download', file => files.push(file.suggestedFilename()))
  await recover(page, 'audit')
  await page.getByRole('link', { name: '查看报告' }).click()
  for (const [label, expected] of [
    ['下载 JSON', '案例不一致'], ['下载 JSON', '未通过验证'], ['下载 JSON', '真值'],
    ['预览 Markdown', '真值'], ['下载 Markdown', '真值'],
  ]) {
    await button(page, label).click()
    await expect(page.getByRole('alert')).toContainText(expected)
    await expect(page.locator('pre')).toHaveCount(0)
  }
  await link(page, '工作台').click()
  await recover(page, 'review-only')
  await page.getByRole('link', { name: '查看报告' }).click()
  for (let i = reports.length - 1; i > 0; i--) {
    await button(page, '下载 JSON').click()
    await expect(page.getByRole('alert')).toContainText('只能获取诊断说明')
  }
  expect(files).toEqual([])
  const download = page.waitForEvent('download')
  await button(page, '下载 JSON').click()
  expect((await download).suggestedFilename()).toBe('DA-Agent-review-only-review.json')
  expect(reports).toHaveLength(0)
  api.verify()
})

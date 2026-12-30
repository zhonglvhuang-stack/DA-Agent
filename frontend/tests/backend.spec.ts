import { test, expect, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { backend, button, link, models, recover, submit } from './backend-fixtures'

async function save(page: Page, label: string) {
  const event = page.waitForEvent('download')
  await button(page, label).click()
  const file = await event
  return { name: file.suggestedFilename(), content: await readFile(await file.path(), 'utf8') }
}

test('真实目录与离线表单相互隔离，按案例自动决定治理范围，默认模型省略编号', async ({ page }) => {
  const payloads: unknown[] = []
  const api = await backend(page, async (route, path, method) => {
    if (path === '/api/tasks' && method === 'POST') {
      payloads.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 'demo-task' } })
    }
    return route.fulfill({ json: { task_id: 'demo-task', status: 'completed', summary: '已完成' } })
  })
  const goal = page.locator('#online-goal')
  await expect(page.getByText('数据来源 模拟 · mock')).toBeVisible()
  await expect(page.getByText('规划来源 实时 · live')).toBeVisible()
  await expect(page.locator('#online-model option[value=team-off]')).toBeDisabled()
  await expect(page.getByRole('radio')).toHaveCount(0)
  await button(page, '开始数据治理').click()
  await expect(page.getByRole('dialog')).toContainText('先执行规则诊断')
  await button(page, '返回修改').click()
  await page.locator('#online-case').selectOption('demo_02')
  await expect(page.getByText('含文本或原始空值，仅供诊断')).toBeVisible()
  await expect(page.getByLabel('本次治理范围')).toContainText('仅支持规则诊断')
  await goal.fill('  检查成绩表  ')
  await button(page, '开始数据治理').click()
  await button(page, '返回修改').click()
  expect(payloads).toHaveLength(0)
  await button(page, '离线演示').click()
  await expect(page.locator('#goal')).toHaveValue('')
  await page.locator('#goal').fill('仅本地')
  await button(page, '后端联调').click()
  await expect(goal).toHaveValue('  检查成绩表  ')
  await submit(page)
  await expect(page.getByText('任务完成', { exact: true })).toBeVisible()
  expect(payloads).toEqual([{ case_id: 'demo_02', mode: 'diagnose', goal: '检查成绩表' }])
  await page.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: async (text: string) => { document.body.dataset.copiedId = text } },
    })
  })
  await button(page, '复制编号').click()
  await expect(page.getByText('任务编号已复制')).toBeVisible()
  await expect(page.locator('body')).toHaveAttribute('data-copied-id', 'demo-task')
  await button(page, '离线演示').click()
  await expect(page.locator('#goal')).toHaveValue('仅本地')
  await expect(button(page, '模型配置')).toHaveCount(0)
  api.verify()
})

test('提交补全参数和指定模型，只创建一次，查询到完成后展示四类结果并逐字节下载报告', async ({ page }) => {
  const payloads: unknown[] = []
  const json = '{"task_id":"test_21","summary":"已完成"}\n'
  const markdown = '# 任务报告\n\n<em>仅作文本</em>\n'
  let count = 0
  const api = await backend(page, async (route, path) => {
    if (path === '/api/tasks') {
      payloads.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { id: 'test_21' } })
    }
    if (path === '/api/tasks/test_21') {
      count++
      return route.fulfill({ json: count === 1 ? { status: 'running', stage: '阶段 1', message: '检查中' } : { status: 'succeeded' } })
    }
    if (path.endsWith('/result')) return route.fulfill({ json: {
      task_id: 'test_21', verified: true, trace: '禁止出现在页面', result: {
        profile: { row_count: 120 }, issues: [{ field: 'grade', reason: '成绩缺失' }],
        completion: { method: '服务端补全' }, metrics: { mae: 1.25 }, api_key: '禁止出现在页面',
      },
    } })
    const md = route.request().url().endsWith('format=md')
    return route.fulfill({ body: md ? markdown : json, contentType: md ? 'text/markdown' : 'application/json' })
  })
  await page.locator('#online-model').selectOption('team-other')
  await link(page, '算法实验').click()
  await page.locator('summary').filter({ hasText: '单项实验' }).click()
  await page.getByRole('radio', { name: '缺失补全' }).check()
  await page.getByLabel('缺失比例').selectOption('0.2')
  await page.getByLabel('随机种子').fill('0')
  await page.getByLabel('实验目标').fill('检验补全')
  await button(page, '开始单项实验').click()
  await button(page, '确认提交').click()
  await expect(page.getByText('检查中', { exact: true })).toBeVisible()
  await expect(button(page, '开始数据治理')).toBeDisabled()
  await expect(page.getByText('任务完成', { exact: true })).toBeVisible()
  expect(payloads).toEqual([{ case_id: 'demo_01', mode: 'completion', goal: '检验补全',
    model_id: 'team-other', params: { missing_rate: 0.2, seed: 0 } }])
  expect(count).toBe(2)
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await expect(page.getByRole('table', { name: '问题清单' })).toContainText('成绩缺失')
  await page.getByText('查看任务结果字段').click()
  await expect(page.locator('pre')).not.toContainText('禁止出现在页面')
  for (const [section, value] of [['数据画像', '120'], ['算法实验', '服务端补全'], ['实验评测', '1.25']]) {
    await link(page, section).click()
    await expect(page.getByRole('heading', { name: section, exact: true }).first()).toBeVisible()
    await expect(page.locator('article.block dd')).toHaveText(value)
  }
  await link(page, '治理报告').click()
  await button(page, '预览 Markdown').click()
  await expect(page.locator('pre')).toContainText('<em>仅作文本</em>')
  await expect(page.locator('pre em')).toHaveCount(0)
  expect(await save(page, '下载 JSON')).toEqual({ name: 'DA-Agent-test_21.json', content: json })
  expect(await save(page, '下载 Markdown')).toEqual({ name: 'DA-Agent-test_21.md', content: markdown })
  api.verify()
})

test('异常检测不携带补全参数，暂停及切换模式均停止查询，按原编号恢复', async ({ page }) => {
  const payloads: unknown[] = []
  let reads = 0
  const api = await backend(page, async (route, path) => {
    if (path === '/api/tasks') {
      payloads.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 's1' } })
    }
    if (path.endsWith('/result')) return route.fulfill({ json: { anomalies: ['T10'] } })
    return route.fulfill({ json: { status: ++reads < 3 ? 'queued' : 'verified' } })
  })
  await link(page, '算法实验').click()
  await page.locator('summary').filter({ hasText: '单项实验' }).click()
  await page.getByRole('radio', { name: '缺失补全' }).check()
  await page.getByLabel('随机种子').fill('42')
  await page.getByRole('radio', { name: '异常检测' }).check()
  await page.getByLabel('实验目标').fill('定位异常')
  await button(page, '开始单项实验').click()
  await button(page, '确认提交').click()
  await expect(page.getByText('等待调度')).toBeVisible()
  await button(page, '暂停查询').click()
  await expect(page.getByText(/后端任务不会因此取消/)).toBeVisible()
  await button(page, '继续查询').click()
  await expect.poll(() => reads).toBe(2)
  await button(page, '离线演示').click()
  await page.waitForTimeout(2150)
  expect(reads).toBe(2)
  await button(page, '后端联调').click()
  await button(page, '继续查询').click()
  await expect(page.getByText('任务完成', { exact: true })).toBeVisible()
  expect(payloads).toEqual([{ case_id: 'demo_01', mode: 'anomaly', goal: '定位异常' }])
  expect(reads).toBe(3)
  api.verify()
})

test('未知状态、网络断开和编号不一致不会自动新建任务或混用结果', async ({ page }) => {
  let read = 0
  const api = await backend(page, async (route, path) => {
    if (path.endsWith('/result')) return route.fulfill({ json: { task_id: 'another', summary: '错误任务数据' } })
    if (++read === 1) return route.fulfill({ json: { status: 'undocumented' } })
    if (read === 2) return route.abort()
    return route.fulfill({ json: { status: 'completed' } })
  })
  await recover(page, '..')
  await expect(page.getByRole('alert')).toContainText('有效的任务编号')
  expect(read).toBe(0)
  await recover(page, 'abc-123')
  await expect(page.getByRole('alert')).toContainText('未识别的状态')
  await button(page, '重新查询').click()
  await expect(page.getByRole('alert')).toContainText('无法连接后端')
  await button(page, '重新查询').click()
  await expect(page.getByRole('alert')).toContainText('任务编号不一致')
  await link(page, '智能诊断').click()
  await expect(page.locator('main')).not.toContainText('错误任务数据')
  expect(api.calls.filter(item => item.startsWith('POST'))).toHaveLength(0)
  api.verify()
})

test('校验错误不泄漏输入，受理信息不完整时禁止自动重发', async ({ page }) => {
  let count = 0
  const api = await backend(page, async route => {
    if (++count === 1) return route.fulfill({ status: 422,
      json: { detail: [{ loc: ['body', 'goal'], msg: 'private-msg', input: 'private-input' }] } })
    return route.fulfill({ status: 202, json: { accepted: true } })
  })
  await button(page, '填入示例').click()
  await submit(page)
  await expect(page.getByRole('alert')).toContainText('治理目标')
  await expect(page.locator('body')).not.toContainText('private-')
  await submit(page)
  await expect(page.getByRole('alert')).toContainText('提交是否成功尚未确认')
  await expect(button(page, '开始数据治理')).toBeDisabled()
  expect(count).toBe(2)
  api.verify()
})

test('失败与待复核不展示未核验结果，错误响应不作为报告下载', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    if (path.endsWith('/report')) return route.fulfill({ status: 409, json: { detail: 'not ready' } })
    if (path.endsWith('/result')) return route.fulfill({ json: { verified: false, metrics: { note: '不可展示的评测值' } } })
    return route.fulfill({ json: { status: path.endsWith('/fail') ? 'failed' : 'completed' } })
  })
  await recover(page, 'fail')
  await expect(page.getByText('任务失败', { exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: '查看报告' })).toHaveCount(0)
  await recover(page, 'review')
  await expect(page.getByText('待复核', { exact: true })).toBeVisible()
  await link(page, '实验评测').click()
  await expect(page.locator('main')).not.toContainText('不可展示的评测值')
  await link(page, '治理报告').click()
  await expect(page.getByRole('heading', { name: '待复核诊断说明' })).toBeVisible()
  const downloads: string[] = []
  page.on('download', file => downloads.push(file.suggestedFilename()))
  await button(page, '下载 JSON').click()
  await expect(page.getByRole('alert')).toContainText('409')
  expect(downloads).toEqual([])
  api.verify()
})

test('目录异常可重试，无默认模型时必须手选，联调错误不会替换为样例', async ({ page }) => {
  const api = await backend(page)
  await page.route('**/api/models', route => route.fulfill({ status: 503 }))
  await button(page, '刷新目录').click()
  await expect(page.getByRole('alert')).toContainText('503')
  await expect(button(page, '开始数据治理')).toBeDisabled()
  await page.route('**/api/models', route => route.fulfill({ json: { ...models, default_model_id: 'absent' } }))
  await button(page, '重试').click()
  await expect(page.getByText(/当前没有可用的默认配置/)).toBeVisible()
  await expect(button(page, '开始数据治理')).toBeDisabled()
  await page.locator('#online-model').selectOption('team-other')
  await expect(button(page, '开始数据治理')).toBeEnabled()
  await link(page, '数据画像').click()
  await expect(page.getByText(/尚未选择后端任务/)).toBeVisible()
  await expect(page.locator('main')).not.toContainText('电商订单')
  api.verify()
})

test('上次结果不会留在下一次失败的提交中，内嵌待复核标记优先于完成状态', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    if (path === '/api/tasks') return route.abort()
    if (path.endsWith('/result')) return route.fulfill({ json: {
      status: 'completed', result: { verified: false, summary: '请复核异常', issues: [{ raw: '隐藏明细' }] },
    } })
    return route.fulfill({ json: { status: 'done' } })
  })
  await recover(page, 'last-job')
  await expect(page.getByText('待复核', { exact: true })).toBeVisible()
  await link(page, '智能诊断').click()
  await expect(page.getByText('请复核异常')).toBeVisible()
  await expect(page.locator('main')).not.toContainText('隐藏明细')
  await link(page, '工作台').click()
  await button(page, '填入示例').click()
  await submit(page)
  await expect(page.getByRole('alert')).toContainText('提交是否成功尚未确认')
  await expect(page.getByText('last-job')).toHaveCount(0)
  await link(page, '治理报告').click()
  await expect(page.getByText(/尚未选择后端任务/)).toBeVisible()
  expect(api.calls.filter(call => call === 'POST /api/tasks')).toHaveLength(1)
  api.verify()
})

test('HTTP 200 的网页、错误详情、错误编号与格式混用都不应保存为报告', async ({ page }) => {
  const files = [
    { body: '<html>not a report</html>', contentType: 'text/html' },
    { json: { detail: 'not ready' } },
    { json: { task_id: 'wrong-id', report: 'not ours' } },
    { json: { detail: 'not markdown' } },
    { body: '# 双列一致性诊断报告\n\n' + 'a'.repeat(32), contentType: 'text/markdown' },
  ]
  const api = await backend(page, async (route, path) => {
    if (path.endsWith('/report')) return route.fulfill(files.shift()!)
    return route.fulfill({ json: { status: 'done', task_id: 'my-task' } })
  })
  const downloads: string[] = []
  page.on('download', file => downloads.push(file.suggestedFilename()))
  await recover(page, 'my-task')
  await page.getByRole('link', { name: '查看报告' }).click()
  for (const [format, error] of [['JSON', '网页'], ['JSON', '报告内容异常'], ['JSON', '编号不一致'],
    ['Markdown', 'Markdown 文件'], ['Markdown', '编号不一致']]) {
    await button(page, '下载 ' + format).click()
    await expect(page.getByRole('alert')).toContainText(error)
  }
  expect(downloads).toEqual([])
  api.verify()
})

test('三个接口同时断线只提示一次，保留草稿，重试可恢复且允许离线演示', async ({ page }) => {
  const api = await backend(page)
  const exit = () => button(page, '切换到离线演示')
  const endpoints = /\/(health|api\/(cases|models))$/
  let offline = true
  await page.route(endpoints, route => offline ? route.abort() : route.fallback())
  await page.locator('#online-goal').fill('重连后保留')
  await page.locator('#online-case').selectOption('demo_02')
  await page.locator('#online-model').selectOption('team-other')
  await button(page, '刷新目录').click()
  await expect(page.getByRole('alert')).toContainText('暂时无法连接后端')
  await expect(page.getByText(/请检查服务、局域网和跨域设置/)).toHaveCount(1)
  await expect(page.locator('#online-case option:checked')).toHaveText('等待案例目录')
  await expect(page.locator('#online-model option:checked')).toHaveText('等待模型目录')
  await expect(page.locator('main')).not.toContainText('此案例暂不支持')
  await expect(button(page, '开始数据治理')).toBeDisabled()
  await page.setViewportSize({ width: 320, height: 740 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)
  offline = false
  await button(page, '重试').click()
  await expect(page.getByText('后端已连接')).toBeVisible()
  await expect(page.locator('#online-goal')).toHaveValue('重连后保留')
  await expect(page.locator('#online-case')).toHaveValue('demo_02')
  await expect(page.locator('#online-model')).toHaveValue('team-other')
  offline = true
  await button(page, '刷新目录').click()
  await exit().click()
  await expect(page.locator('#goal')).toHaveValue('')
  await page.reload()
  await expect(button(page, '离线演示')).toHaveAttribute('aria-pressed', 'true')
  await expect(button(page, '开始数据治理')).toBeVisible()
  api.verify()
})

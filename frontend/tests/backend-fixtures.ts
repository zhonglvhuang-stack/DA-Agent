import { expect, test, type Page, type Route } from '@playwright/test'

export const cases = [
  { case_id: 'demo_01', name: '数值实验', source: 'synthetic', modes: ['diagnose', 'completion', 'anomaly'], reason: '' },
  { case_id: 'demo_02', name: '学生成绩缺失和重复', source: 'synthetic', modes: ['diagnose'], reason: '含文本或原始空值，仅供诊断' },
]
export const models = {
  default_model_id: 'team-flash',
  models: [
    { id: 'team-flash', model: 'team/flash', configured: true },
    { id: 'team-other', model: 'team/other', configured: true },
    { id: 'team-off', model: 'team/off', configured: false },
  ],
}
export const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
export const link = (page: Page, name: string) => page.getByRole('navigation').getByRole('link', { name, exact: true })
export async function backend(page: Page, handle?: (route: Route, path: string, verb: string) => Promise<void>, stream = false, catalog = cases) {
  const calls: string[] = []
  const secrets: string[] = []
  const errors: string[] = []
  const origin = test.info().project.use.baseURL
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', async route => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    const verb = request.method()
    if (url.origin !== origin) {
      errors.push('Unexpected origin ' + url.origin)
      return route.abort()
    }
    if (path !== '/health' && !path.startsWith('/api/')) return route.continue()
    calls.push(verb + ' ' + path + url.search)
    if (!path.startsWith('/api/model-configs') && request.headers()['x-admin-token']) secrets.push(path)
    if (path === '/health') return route.fulfill({ json: { status: 'ok', source: 'mock', planner_source: 'live' } })
    if (path === '/api/cases') return route.fulfill({ json: catalog })
    if (path === '/api/models') return route.fulfill({ json: models })
    if (!stream && path.endsWith('/stream')) return route.fulfill({ status: 404 })
    if (handle) return handle(route, path, verb)
    errors.push('Unexpected request ' + path)
    return route.fulfill({ status: 404 })
  })
  await page.goto('/')
  await button(page, '后端联调').click()
  await expect(page.getByText('后端已连接', { exact: true })).toBeVisible()
  return {
    calls,
    verify: () => {
      expect(errors).toEqual([])
      expect(secrets).toEqual([])
    },
  }
}

export async function submit(page: Page) {
  await button(page, '开始数据治理').click()
  await button(page, '确认提交').click()
}

export async function recover(page: Page, id: string) {
  const input = page.getByLabel('任务编号', { exact: true })
  if (!await input.isVisible()) await page.getByText('按任务编号查询', { exact: true }).click()
  await input.fill(id)
  await button(page, '查询').click()
}

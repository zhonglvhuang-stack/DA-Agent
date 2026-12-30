import { expect, test, type Page } from '@playwright/test'
import { backend, button, models } from './backend-fixtures'

// Deliberately fictitious markers. No test uses a real token or calls a model.
const token = 'dummy-admin-for-browser-test'
const key = 'dummy-provider-for-browser-test'
const root = '/api/model-configs'
const config = {
  id: 'team-flash', model: 'team/flash', base_url: 'https://service.example/v1',
  timeout: 20, enabled: true, has_api_key: true,
}

async function open(page: Page) {
  await button(page, '模型配置').click()
  await page.locator('#admin-token').fill(token)
  await button(page, '读取配置').click()
  await expect(page.getByRole('article', { name: config.id })).toBeVisible()
}

async function input(page: Page) {
  await page.locator('#admin-token').fill(token)
  await page.getByLabel('配置别名（选填）').fill('team-new')
  await page.getByLabel('API 根地址', { exact: true }).fill('https://service.example/v1')
  await page.getByLabel('模型名称', { exact: true }).fill('team/new')
  await page.getByLabel('供应商密钥（选填）').fill(key)
}

async function noSecrets(page: Page) {
  const output = await page.evaluate(() => [document.documentElement.innerHTML, JSON.stringify(localStorage),
    JSON.stringify(sessionStorage), document.cookie, location.href].join(' '))
  for (const value of [token, key]) expect(output).not.toContain(value)
}

function confirm(page: Page, yes = true) {
  const event = page.waitForEvent('dialog')
  page.once('dialog', dialog => yes ? dialog.accept() : dialog.dismiss())
  return event
}

test('添加 API 和测试各自触发，保存后刷新运行模型，普通任务无管理凭证', async ({ page }) => {
  const writes: object[] = []
  let created = false
  const api = await backend(page, async (route, path, method) => {
    const req = route.request()
    if (path === '/api/tasks') {
      writes.push(req.postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 'new-task' } })
    }
    if (path.startsWith('/api/tasks/')) return route.fulfill({ json: { status: 'done', message: '完成' } })
    expect(req.headers()['x-admin-token']).toBe(token)
    if (method === 'POST') writes.push(req.postDataJSON())
    if (path === root + '/test') return route.fulfill({ json: {
      ok: false, model: 'team/new', elapsed_ms: 80, http_status: 401, error: 'rejected ' + key,
    } })
    const item = { ...config, model: 'team/new', id: 'team-new', api_key: key }
    if (method === 'POST') {
      created = true
      return route.fulfill({ status: 201, json: item })
    }
    return route.fulfill({ json: [item] })
  })
  await page.route('**/api/models', route => {
    expect(route.request().headers()['x-admin-token']).toBeUndefined()
    return route.fulfill({ json: {
      ...models, models: [...models.models, ...(created ? [{ id: 'team-new', model: 'team/new', configured: true }] : [])],
    } })
  })
  await button(page, '添加 API').click()
  await input(page)
  await noSecrets(page)
  expect(api.calls.some(item => item.includes(root))).toBe(false)
  const cancel = confirm(page, false)
  await button(page, '测试连接').click()
  expect((await cancel).message()).toContain('team/new')
  expect(writes).toHaveLength(0)
  const accepted = confirm(page)
  await button(page, '测试连接').click()
  await accepted
  await expect(page.getByRole('alert')).toContainText('连接失败 · team/new · 80 ms · HTTP 401')
  await noSecrets(page)
  await button(page, '保存配置').click()
  await expect(page.getByText('已保存配置「team-new」。')).toBeVisible()
  await expect(page.getByRole('article')).toContainText('已配置密钥')
  await noSecrets(page)
  await button(page, '关闭模型配置').click()
  await page.locator('#online-model').selectOption('team-new')
  await button(page, '填入示例').click()
  const goal = await page.locator('#online-goal').inputValue()
  await button(page, '开始数据治理').click()
  await button(page, '确认提交').click()
  await expect(page.getByText('任务完成', { exact: true })).toBeVisible()
  const body = { base_url: config.base_url, model: 'team/new', name: 'team-new', enabled: true, timeout: 20, api_key: key }
  expect(writes).toEqual([body, body, { case_id: 'demo_01', mode: 'anomaly', goal, model_id: 'team-new' }])
  expect(api.calls.filter(item => item.includes(root))).toEqual(['POST ' + root + '/test', 'POST ' + root, 'GET ' + root])
  await button(page, '模型配置').click()
  await expect(page.locator('#admin-token')).toHaveValue('')
  await noSecrets(page)
  api.verify()
})

test('读取、编辑、保留／替换／清除密钥、启停和删除均使用选中编号，并刷新可选项', async ({ page }) => {
  const writes: object[] = []
  const item = { ...config }
  let removed = false
  const api = await backend(page, async (route, path, method) => {
    const req = route.request()
    expect(req.headers()['x-admin-token']).toBe(token)
    if (path === root) return route.fulfill({ json: removed ? [] : [item] })
    if (path === root + '/' + config.id + '/test') {
      expect(req.postData()).toBeNull()
      return route.fulfill({ json: { ok: true, model: item.model, elapsed_ms: 35 } })
    }
    expect(path).toBe(root + '/' + config.id)
    if (method === 'PATCH') {
      const { api_key, ...fields } = req.postDataJSON()
      writes.push(req.postDataJSON())
      Object.assign(item, fields)
      if (api_key !== undefined) item.has_api_key = !!api_key
    }
    if (method === 'DELETE') {
      removed = true
      return route.fulfill({ status: 204 })
    }
    return route.fulfill({ json: item })
  })
  await page.locator('#online-model').selectOption(config.id)
  await page.route('**/api/models', route => route.fulfill({ json: {
    ...models, models: models.models.filter(model => model.id !== config.id || (item.enabled && !removed)),
  } }))
  await open(page)
  await button(page, '编辑').click()
  await page.getByLabel('模型名称', { exact: true }).fill('team/v2')
  await button(page, '保存修改').click()
  await expect(page.getByRole('article')).toContainText('team/v2')
  await button(page, '编辑').click()
  await page.getByLabel('API 根地址', { exact: true }).fill('https://new.example/v1')
  await button(page, '保存修改').click()
  await expect(page.getByRole('alert')).toContainText('请为新地址替换或清除密钥')
  await page.getByLabel('密钥处理').selectOption('replace')
  await page.getByLabel('新供应商密钥').fill(key)
  await button(page, '保存修改').click()
  await expect(page.getByRole('article')).toContainText('new.example')
  await button(page, '编辑').click()
  await page.getByLabel('密钥处理').selectOption('clear')
  const clear = confirm(page)
  await button(page, '保存修改').click()
  expect((await clear).message()).toContain(config.id)
  await expect(page.getByText('未配置密钥 · 超时 20')).toBeVisible()
  const disable = confirm(page)
  await button(page, '停用').click()
  await disable
  await expect(page.getByText('已停用', { exact: true })).toBeVisible()
  await expect(page.locator('#online-model option[value=team-flash]')).toHaveCount(0)
  const check = confirm(page)
  await button(page, '测试连接').click()
  await check
  await expect(page.getByText(/连接成功 · team\/v2 · 35 ms/)).toBeVisible()
  const enable = confirm(page)
  await button(page, '启用').click()
  await enable
  await expect(page.getByText('已启用', { exact: true })).toBeVisible()
  const cancel = confirm(page, false)
  await button(page, '删除').click()
  expect((await cancel).message()).toContain(config.id)
  expect(removed).toBe(false)
  const remove = confirm(page)
  await button(page, '删除').click()
  await remove
  await expect(page.getByText(/暂无模型配置/)).toBeVisible()
  await button(page, '关闭模型配置').click()
  await expect(page.getByText(/原模型已不可用/)).toBeVisible()
  await expect(button(page, '开始数据治理')).toBeDisabled()
  expect(writes).toEqual([
    { model: 'team/v2' }, { base_url: 'https://new.example/v1', api_key: key },
    { api_key: null }, { enabled: false }, { enabled: true },
  ])
  expect(api.calls.filter(item => item.startsWith('DELETE'))).toEqual(['DELETE ' + root + '/' + config.id])
  await noSecrets(page)
  api.verify()
})

test('权限和校验错误不会回显令牌或密钥，别名与供应商地址先在前端校验', async ({ page }) => {
  let attempts = 0
  const api = await backend(page, async route => {
    if (++attempts === 1) return route.fulfill({ status: 403, json: { detail: token } })
    return route.fulfill({ status: 422, json: { detail: [{ loc: ['body', 'api_key'], input: key, msg: key }] } })
  })
  await button(page, '模型配置').click()
  await button(page, '读取配置').click()
  await expect(page.getByRole('alert')).toContainText('管理员令牌')
  expect(attempts).toBe(0)
  await page.locator('#admin-token').fill(token)
  await button(page, '读取配置').click()
  await expect(page.getByRole('alert')).toContainText('403')
  await noSecrets(page)
  await page.getByRole('dialog').getByRole('button', { name: '添加 API' }).click()
  await input(page)
  await page.getByLabel('配置别名（选填）').fill('-invalid')
  await button(page, '保存配置').click()
  await expect(page.getByRole('alert')).toContainText('别名')
  await page.getByLabel('配置别名（选填）').fill('')
  await page.getByLabel('API 根地址', { exact: true }).fill('https://service.example/v1?key=reject')
  await button(page, '保存配置').click()
  await expect(page.getByRole('alert')).toContainText('根地址')
  expect(attempts).toBe(1)
  await page.getByLabel('API 根地址', { exact: true }).fill(config.base_url)
  await button(page, '保存配置').click()
  await expect(page.getByRole('alert')).toContainText('供应商密钥')
  expect(attempts).toBe(2)
  await noSecrets(page)
  await page.keyboard.press('Escape')
  await button(page, '添加 API').click()
  await expect(page.locator('#admin-token')).toHaveValue('')
  await expect(page.getByLabel('供应商密钥（选填）')).toHaveValue('')
  api.verify()
})

test('模型配置在窄屏可操作，窗口关闭后不保留凭证，不会自动读取管理员接口', async ({ page }) => {
  const api = await backend(page)
  for (const width of [1366, 1024, 881, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 740 })
    await button(page, '添加 API').click()
    await input(page)
    const dialog = page.getByRole('dialog', { name: '模型配置' })
    await expect(dialog).toBeVisible()
    expect(await dialog.evaluate(element => element.scrollWidth - element.clientWidth)).toBe(0)
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
  }
  expect(api.calls).toHaveLength(3)
  await button(page, '打开导航').click()
  await button(page, '模型配置').click()
  await expect(page.locator('#admin-token')).toHaveValue('')
  await noSecrets(page)
  api.verify()
})

test('令牌变化会收起旧配置，页面离开时卸载输入框', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    expect(route.request().method()).toBe('GET')
    return route.fulfill({ json: path === root ? [config] : config })
  })
  await open(page)
  await button(page, '编辑').click()
  await page.getByLabel('密钥处理').selectOption('replace')
  await page.getByLabel('新供应商密钥').fill(key)
  await page.locator('#admin-token').fill('changed-for-test')
  await expect(page.getByLabel('新供应商密钥')).toHaveCount(0)
  await expect(page.getByRole('article')).toHaveCount(0)
  await page.evaluate(() => { window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true })) })
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await button(page, '模型配置').click()
  await expect(page.locator('#admin-token')).toHaveValue('')
  await noSecrets(page)
  api.verify()
})

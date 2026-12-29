import { loadEnv } from 'vite'

const origin = 'http://localhost:5173'
const value = (loadEnv('development', process.cwd(), 'VITE_API_BASE_URL').VITE_API_BASE_URL ?? '').trim()
const endpoints = [
  'GET /health', 'GET /api/models', 'GET /api/cases', 'POST /api/tasks',
  'GET /api/tasks/{task_id}', 'GET /api/tasks/{task_id}/result', 'GET /api/tasks/{task_id}/report',
  'GET /api/tasks/{task_id}/timeline',
  'GET /api/tasks/{task_id}/stream', 'POST /api/datasets/upload', 'GET /api/datasets/{dataset_id}/preview',
  'GET /api/model-configs', 'POST /api/model-configs', 'POST /api/model-configs/test',
  'GET /api/model-configs/{config_id}', 'PATCH /api/model-configs/{config_id}',
  'DELETE /api/model-configs/{config_id}', 'POST /api/model-configs/{config_id}/test',
]

function baseAddress() {
  try {
    if (!/^(?:https?:\/\/|\/(?!\/))/i.test(value) || /[\\?#]/.test(value)) return ''
    const url = new URL(value, origin)
    if (url.username || url.password || /\/(?:docs|openapi\.json)\/?$/.test(url.pathname)) return ''
    return url.href.replace(/\/+$/, '').replace(/\/api$/, '')
  } catch { return '' }
}

function describe(path, data) {
  switch (path) {
    case '/health':
      if (data.status !== 'ok') throw new Error('服务状态不是 ok')
      return '服务状态正常'
    case '/api/models':
      if (!Array.isArray(data.models) || !data.models.every(item => item.id && item.model && typeof item.configured === 'boolean')) break
      return '可选模型 ' + data.models.filter(item => item.configured).length + ' 个，默认项'
        + (data.models.some(item => item.id === data.default_model_id && item.configured) ? '可用' : '不可用')
    case '/api/cases':
      if (!Array.isArray(data) || !data.every(item => item.case_id && item.name && Array.isArray(item.modes))) break
      return '案例 ' + data.length + ' 个'
    case '/openapi.json': {
      const changed = endpoints.filter(entry => {
        const [verb, route] = entry.split(' ')
        const operation = data.paths?.[route]?.[verb.toLowerCase()]
        return !operation || Boolean(operation.security?.length) !== route.startsWith('/api/model-configs')
      })
      if (changed.length) throw new Error('请核对接口或权限标记 ' + changed.join('，'))
      const mode = data.components?.schemas?.Task?.properties?.mode?.enum ?? []
      if (!['diagnose', 'completion', 'anomaly'].every(name => mode.includes(name))) {
        throw new Error('任务模式枚举已变化，请核对提交字段')
      }
      return endpoints.length + ' 个前端操作与文档匹配'
    }
  }
  throw new Error('返回结构与当前前端约定不符')
}

const base = baseAddress()
if (!base) {
  console.error('请在 .env.development.local 配置 VITE_API_BASE_URL，只填服务根地址。')
  process.exitCode = 1
} else {
  console.log('只读检查。不会提交任务、调用模型或传输令牌。')
  await Promise.all(['/health', '/api/cases', '/api/models', '/openapi.json'].map(async path => {
    let received = false
    try {
      const res = await fetch(base + path, {
        method: 'GET', redirect: 'error', credentials: 'omit', signal: AbortSignal.timeout(8000),
        headers: { Accept: 'application/json', Origin: origin },
      })
      received = true
      if (!res.ok) throw new Error('HTTP ' + res.status)
      const data = await res.json()
      const summary = describe(path, data)
      const cors = res.headers.get('access-control-allow-origin')
      if (path !== '/openapi.json' && new URL(base).origin !== origin && cors !== '*' && cors !== origin) {
        throw new Error('HTTP 200，未允许开发页来源 ' + origin)
      }
      console.log('✓ GET', path, res.status, summary)
    } catch (error) {
      const issue = error.name === 'TimeoutError' ? '等待响应超时'
        : !received ? '无法建立连接，请检查网络、服务或地址'
          : error instanceof SyntaxError || error instanceof TypeError ? '返回格式异常' : error.message
      console.error('× GET', path, issue)
      process.exitCode = 1
    }
  }))
}

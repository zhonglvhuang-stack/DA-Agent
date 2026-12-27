import { ApiError, object, pathId, request, string, validId } from './http'

interface ConnectionFields {
  base_url: string
  model: string
  timeout: number
  enabled: boolean
}
export interface ConfigView extends ConnectionFields {
  id: string
  has_api_key: boolean
}
export interface ConfigCreate extends ConnectionFields {
  name?: string
  api_key?: string
}
export type ConfigChanges = Partial<ConnectionFields> & { api_key?: string | null }

export function validProvider(url: string) {
  if (!/^https?:\/\//i.test(url) || /[\s\\?#]/.test(url) || url.length > 1024) return false
  try {
    const value = new URL(url)
    return !value.username && !value.password
  } catch {
    return false
  }
}

function view(data: unknown, id?: string): ConfigView {
  if (!object(data) || !validId(data.id) || (id && data.id !== id)
    || !string(data.model) || !string(data.base_url) || !validProvider(data.base_url)
    || typeof data.enabled !== 'boolean' || typeof data.has_api_key !== 'boolean'
    || typeof data.timeout !== 'number' || !Number.isFinite(data.timeout)) {
    throw new ApiError('配置详情格式异常，请核对后端返回的编号、地址和字段。')
  }
  return {
    id: data.id, model: data.model, base_url: data.base_url, timeout: data.timeout,
    enabled: data.enabled, has_api_key: data.has_api_key,
  }
}

// A probe's error may include a provider response. Keep only known, non-sensitive metadata.
function probe(data: unknown) {
  if (!object(data) || typeof data.ok !== 'boolean' || !string(data.model) || typeof data.elapsed_ms !== 'number') {
    throw new ApiError('测试结果缺少连接状态、模型或耗时。')
  }
  const status = typeof data.http_status === 'number' ? data.http_status : undefined
  let hint = '请检查 API 地址、模型名称和密钥。'
  if (status === 401 || status === 403) hint = '请检查供应商密钥和模型权限。'
  else if (status === 429) hint = '请检查供应商额度或等待限流解除。'
  else if (status === 404) hint = '请检查 API 根地址和模型名称。'
  else if (status && status >= 500) hint = '供应商服务异常，请稍后再试。'
  return { ok: data.ok, model: data.model, elapsed: data.elapsed_ms, status, hint: data.ok ? '' : hint }
}

const root = '/api/model-configs'
const byId = (id: string) => root + '/' + pathId(id)

// This client is constructed by the open admin dialog. It never shares headers with public calls.
export function modelConfigs(adminToken: string, signal: AbortSignal) {
  const auth = { adminToken, signal }
  return {
    async list() {
      const records = await request(root, auth)
      if (!Array.isArray(records)) throw new ApiError('无法识别模型配置列表。')
      return records.map(record => view(record))
    },
    async get(id: string) {
      return view(await request(byId(id), auth), id)
    },
    async create(body: ConfigCreate) {
      return view(await request(root, { ...auth, method: 'POST', body }))
    },
    async update(id: string, body: ConfigChanges) {
      return view(await request(byId(id), { ...auth, method: 'PATCH', body }), id)
    },
    async remove(id: string) {
      await request(byId(id), { ...auth, method: 'DELETE' })
    },
    async test(config: ConfigCreate | string) {
      const stored = typeof config === 'string'
      return probe(await request(stored ? byId(config) + '/test' : root + '/test', {
        ...auth, method: 'POST', body: stored ? undefined : config, timeout: 135000,
      }))
    },
  }
}

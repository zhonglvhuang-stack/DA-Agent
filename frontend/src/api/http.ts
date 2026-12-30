import { configuredBackend } from '../stores/connection'
import { object } from '../utils/json'
export { object, type JsonObject } from '../utils/json'

export function string(value: unknown): value is string {
  return typeof value === 'string' && !!value.trim()
}

export class ApiError extends Error {
  constructor(message: string, readonly status?: number) { super(message) }
}
export function explain(error: unknown) {
  return error instanceof ApiError ? error.message : '请求失败，请稍后重试。'
}

function readBase() {
  try {
    if (configuredBackend && !/^(?:https?:\/\/|\/(?!\/))/i.test(configuredBackend)) return ''
    const url = new URL(configuredBackend || '/', window.location.origin)
    if (!/^https?:$/.test(url.protocol) || url.username || url.password || url.search || url.hash
      || /\\/.test(configuredBackend) || /\/(?:docs|openapi\.json)\/?$/.test(url.pathname)) return ''
    return url.href.replace(/\/+$/, '')
  } catch {
    return ''
  }
}
export const apiBase = readBase()
export function apiUrl(path: string) {
  if (!apiBase) throw new ApiError('后端地址无效，请检查 VITE_API_BASE_URL。')
  return apiBase + (apiBase.endsWith('/api') && path.startsWith('/api/') ? path.slice(4) : path)
}
export function secureTransport(address: string) {
  const url = new URL(address)
  return url.protocol === 'https:' || ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
}

export function pathId(id: string) {
  if (!validId(id)) throw new ApiError('编号无效，请核对后再查询。')
  return encodeURIComponent(id)
}
export function validId(id: unknown): id is string {
  return string(id) && id === id.trim() && !/[/\\?#\u0000-\u001f\u007f]/.test(id) && id !== '.' && id !== '..'
}

// FastAPI validation failures can contain copies of secrets in input, ctx or msg.
const fields = new Map(Object.entries({
  name: '配置别名', model: '模型名称', base_url: 'API 根地址', api_key: '供应商密钥',
  timeout: '超时', enabled: '启用状态', case_id: '数据案例', mode: '运行模式', goal: '治理目标',
  params: '运行参数', model_id: '运行模型', 'x-admin-token': '管理员令牌',
}))
function problem(status: number, body: unknown, fileError?: string) {
  if (fileError && object(body)) {
    const detail = body.message ?? body.detail
    if (typeof detail === 'string' && detail.trim() && detail.length <= 240 &&
      !/authorization|password|api.?key|token|secret|bearer|sk-|traceback|[<>]/i.test(detail)) return detail.trim()
  }
  if (fileError) return fileError
  if (status === 422 && object(body) && Array.isArray(body.detail)) {
    const invalid = new Set<string>()
    for (const issue of body.detail) {
      if (!object(issue) || !Array.isArray(issue.loc)) continue
      for (const part of issue.loc) {
        const label = typeof part === 'string' && fields.get(part.toLowerCase())
        if (label) invalid.add(label)
      }
    }
    if (invalid.size) return '请检查' + [...invalid].join('、') + '的填写格式或取值范围。'
  }
  switch (status) {
    case 401: case 403: return '没有访问权限，请检查管理员令牌或联系后端负责人。'
    case 404: return '找不到对应的记录或接口，请核对编号和后端地址。'
    case 409: return '当前状态与操作冲突，请检查配置是否重名或任务是否已就绪。'
    case 422: return '输入未通过后端校验，请核对必填字段和取值范围。'
    case 429: return '请求过于频繁或额度不足，请稍后重试。'
    default: return status >= 500 ? '后端服务暂时出错，请稍后再试。' : '服务未接受本次请求。'
  }
}

export type ReportFormat = 'json' | 'md' | 'xlsx'
const excelMime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
const excelErrors: Record<number, string> = {
  404: 'Excel 文件不存在。', 409: '当前任务没有可下载的 Excel 文件。', 503: '文件存储暂不可用，请稍后重试。',
}

interface RequestOptions {
  signal: AbortSignal
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: object
  adminToken?: string
  timeout?: number
  report?: ReportFormat
  dataset?: boolean
}

export async function request(path: string, options: RequestOptions): Promise<unknown> {
  if (!apiBase) throw new ApiError('后端地址无效，请检查 VITE_API_BASE_URL。')
  const excel = options.report === 'xlsx'
  const headers = new Headers({ Accept: excel ? excelMime
    : options.report === 'md' ? 'text/markdown, text/plain, application/octet-stream' : 'application/json' })
  const form = options.body instanceof FormData ? options.body : undefined
  if (options.body && !form) headers.set('Content-Type', 'application/json')
  if (options.adminToken !== undefined) {
    if (!path.startsWith('/api/model-configs') || !/^[\x21-\x7E]+$/.test(options.adminToken)) {
      throw new ApiError('管理员令牌格式无效，请核对后再试。')
    }
    headers.set('X-Admin-Token', options.adminToken)
  }
  const deadline = AbortSignal.timeout(options.timeout ?? 12000)
  try {
    const response = await fetch(apiUrl(path), {
      method: options.method ?? 'GET', headers,
      body: form ?? (options.body ? JSON.stringify(options.body) : undefined),
      credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer', redirect: 'error',
      signal: AbortSignal.any([options.signal, deadline]),
    })
    if (!response.ok) {
      let detail: unknown
      if (response.status === 422 || options.dataset) detail = await response.json().catch(() => null)
      const fileErrors: Record<number, string> = {
        404: '文件编号不存在或已过期，请重新选择文件。', 413: '文件或表格超过大小限制。', 415: '不支持这种文件格式。',
        422: '请检查表头、文件内容与工作表序号。', 503: '文件读取或存储服务暂时不可用。',
      }
      const message = excel && excelErrors[response.status] ? excelErrors[response.status]
        : options.dataset ? problem(response.status, detail, fileErrors[response.status])
        : problem(response.status, detail)
      throw new ApiError(message + '（HTTP ' + response.status + '）', response.status)
    }
    if (options.method === 'DELETE') {
      if (response.status !== 204) throw new ApiError('删除结果未确认，请重新读取配置。')
      return
    }
    const mime = response.headers.get('Content-Type')?.toLowerCase() ?? ''
    if (excel && mime.split(';')[0].trim() !== excelMime) {
      throw new ApiError('未收到有效的 Excel 文件，请稍后重试下载。')
    }
    if (mime.includes('text/html')) {
      throw new ApiError('收到网页而非接口数据，请检查后端地址和代理配置。')
    }
    if (options.report) {
      const file = await response.blob()
      if (response.status !== 200 || !file.size) {
        throw new ApiError('报告未就绪或文件格式异常，请稍后重试。')
      }
      return file
    }
    return await response.json() as unknown
  } catch (cause) {
    if (cause instanceof ApiError) throw cause
    if (options.signal.aborted) throw new ApiError('已停止本次查询。')
    if (deadline.aborted) throw new ApiError('等待后端响应超时，请检查连接。')
    if (cause instanceof SyntaxError) throw new ApiError('接口没有返回有效的 JSON，请检查后端响应。')
    throw new ApiError('无法连接后端，请检查服务、局域网和跨域设置。')
  }
}

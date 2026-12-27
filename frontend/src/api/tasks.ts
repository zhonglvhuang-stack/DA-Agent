import { ApiError, object, pathId, request, string, validId, type JsonObject } from './http'
import type { wireMode } from './catalog'

export interface TaskRequest {
  case_id: string
  goal: string
  mode: typeof wireMode[keyof typeof wireMode]
  model_id?: string
  params?: { missing_rate?: number, seed?: number }
}

export const states = {
  queued: '等待调度', running: '正在运行', complete: '任务完成',
  review: '待复核', failed: '任务失败', unknown: '状态待确认',
}
export type TaskState = keyof typeof states

// These aliases stay in the adapter until the service specifies its response schema.
function stateOf(data: JsonObject): TaskState {
  const status = String(data.status ?? data.state ?? '').toLowerCase().trim().replaceAll('-', '_')
  if (['failed', 'failure', 'error', 'cancelled', 'canceled', 'rejected'].includes(status)) return 'failed'
  if (['queued', 'queue', 'pending', 'created', 'accepted', 'waiting'].includes(status)) return 'queued'
  if (['running', 'processing', 'in_progress', 'started', 'executing'].includes(status)) return 'running'
  if (['unverified', 'needs_review', 'need_review', 'pending_review', 'review', 'review_required', 'requires_review', 'manual_review'].includes(status)
    || data.verified === false || data.needs_review === true || data.requires_review === true
    || data.verification_status === 'unverified' || data.verification_status === 'pending_review') return 'review'
  if (['completed', 'complete', 'succeeded', 'success', 'done', 'finished', 'verified'].includes(status)) return 'complete'
  return 'unknown'
}

function envelope(data: unknown) {
  if (!object(data)) throw new ApiError('无法识别任务响应，请与后端核对格式。')
  if (object(data.data) && !('status' in data) && !('task_id' in data) && !('id' in data)) return data.data
  return data
}

function checkTask(data: JsonObject, id: string) {
  const returned = data.task_id ?? data.id
  if (returned != null && String(returned) !== id) throw new ApiError('后端返回的任务编号不一致，已停止显示。')
}

function label(value: unknown) {
  return typeof value === 'number' || string(value) ? String(value).slice(0, 500) : ''
}

export async function submit(input: TaskRequest, signal: AbortSignal) {
  const response = await request('/api/tasks', { signal, method: 'POST', body: input })
  const data = object(response) ? envelope(response) : {}
  const value = data.task_id ?? data.id ?? response
  const id = typeof value === 'number' && Number.isSafeInteger(value) ? String(value) : value
  if (!validId(id)) throw new ApiError('响应中没有可识别的任务编号。')
  return id
}

export async function progress(id: string, signal: AbortSignal) {
  const data = envelope(await request('/api/tasks/' + pathId(id), { signal }))
  checkTask(data, id)
  return {
    state: stateOf(data), status: label(data.status ?? data.state), stage: label(data.stage ?? data.phase),
    source: label(data.source), message: label(data.message ?? data.description ?? data.detail ?? data.note ?? data.reason),
  }
}

// Do not put credentials, raw traces or unverified tool logs in application state.
const privateField = /api[_-]?key|token|password|secret|authorization|trace|raw[_-]?(?:request|response|output)|tool[_-]?(?:call|output)|headers/i
function publicFields(data: JsonObject): JsonObject {
  return JSON.parse(JSON.stringify(data, (key, value) => privateField.test(key) ? undefined : value))
}
export async function result(id: string, signal: AbortSignal) {
  const data = envelope(await request('/api/tasks/' + pathId(id) + '/result', { signal }))
  checkTask(data, id)
  if (!Object.keys(data).length) throw new ApiError('结果尚未就绪，请稍后重新查询。')
  const levels = [data, data.result, data.data].filter(object)
  for (const level of levels) if (level.task_id != null) checkTask(level, id)
  const states = levels.map(stateOf)
  if (states.includes('running') || states.includes('queued')) throw new ApiError('任务仍在运行，请稍后重新查询。')
  const state = states.includes('failed') ? 'failed' : states.includes('review') ? 'review' : states[0]
  return { state, body: publicFields(data) }
}

export async function report(id: string, format: 'json' | 'md', signal: AbortSignal) {
  const file = await request('/api/tasks/' + pathId(id) + '/report?format=' + format, { signal, report: format })
  if (!(file instanceof Blob)) throw new ApiError('未收到报告文件。')
  const text = (await file.text()).trim()
  if (!text || /^<(?:!doctype|html)\b/i.test(text)) throw new ApiError('报告文件为空或返回了网页。')
  if (format === 'md') {
    if (file.type.includes('json') || /^\{\s*"(?:detail|error)"\s*:/.test(text)) {
      throw new ApiError('后端没有返回 Markdown 文件，请检查报告是否已就绪。')
    }
  } else {
    let data: unknown
    try { data = JSON.parse(text) } catch { throw new ApiError('报告没有返回有效的 JSON 数据。') }
    if (object(data) && data.task_id != null) checkTask(data, id)
    if ((!object(data) && !Array.isArray(data)) || (object(data) && (data.ok === false
      || (Object.keys(data).length === 1 && ('detail' in data || 'error' in data))))) {
      throw new ApiError('报告内容异常，请检查任务状态。')
    }
  }
  return file
}

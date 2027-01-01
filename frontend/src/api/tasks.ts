import { ApiError, object, pathId, request, validId, type JsonObject, type ReportFormat } from './http'
import { missingRates, rateHint, type wireMode } from './catalog'
import { containsReviewOutput, diagnosticResult, groundTruth, hasDetectionScore, publicResult, publicText, taskLayers } from '../utils/taskResults'
import { executionOf, resultExecution } from '../utils/execution'
import { reviewPlan, splitDetection } from '../utils/reviewCounts'
import { matchesTaskDetails } from '../utils/detailSource'

export interface Target {
  caseId: string
  datasetId?: string
  sheetIndex?: number
}
export class CaseMismatch extends ApiError {
  constructor(readonly actual: string) {
    super('任务与当前案例不一致，请切换到对应案例后再查询。')
  }
}
export type TaskRequest = {
  goal: string
  model_id?: string
  params?: { missing_rate?: typeof missingRates[number], seed?: number, rank?: number, n_iter_max?: number,
    numeric_columns?: string[], label_column?: string }
} & ({ case_id: string, mode: 'governance' | typeof wireMode[keyof typeof wireMode] } |
    { dataset_id: string, sheet_index?: number, mode: 'diagnose' | 'anomaly' | 'completion' | 'governance' })

export const states = {
  queued: '等待调度', running: '正在运行', complete: '任务完成',
  review: '待复核', failed: '任务失败', unknown: '状态待确认',
}
export type TaskState = keyof typeof states

// These aliases stay in the adapter until the service specifies its response schema.
const reviewStates = new Set(['unverified', 'needs_review', 'need_review', 'pending_review', 'review',
  'review_required', 'requires_review', 'manual_review'])
function normalizeStatus(value: unknown) {
  return String(value ?? '').toLowerCase().trim().replaceAll('-', '_')
}
function verificationStates(data: JsonObject) {
  return [data.verification_status, object(data.verification) ? data.verification.status : undefined].map(normalizeStatus)
}
export function stateOf(data: JsonObject): TaskState {
  const status = normalizeStatus(data.status ?? data.state)
  if (['failed', 'failure', 'error', 'cancelled', 'canceled', 'rejected'].includes(status)) return 'failed'
  if (['queued', 'queue', 'pending', 'created', 'accepted', 'waiting'].includes(status)) return 'queued'
  if (['running', 'processing', 'in_progress', 'started', 'executing'].includes(status)) return 'running'
  if (reviewStates.has(status) || verificationStates(data).some(value => reviewStates.has(value))
    || data.verified === false || data.needs_review === true || data.requires_review === true
    || (object(data.verification) && data.verification.needs_review === true)) return 'review'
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
  return publicText(value).slice(0, 500)
}

function rejection(layer: JsonObject) {
  if (['real_completion', 'controlled_completion'].includes(String(layer.mode)) && object(layer.validation)
    && (!Object.keys(layer.validation).length || Object.values(layer.validation).some(value => value !== true))) {
    return '补全结果未通过专项验证。'
  }
  const verification = object(layer.verification) ? layer.verification : undefined
  if (verification?.passed === false || layer.passed === false || layer.verification === false
    || verificationStates(layer).some(status => ['failed', 'rejected', 'invalid'].includes(status))) {
    const raw = label(verification?.reason ?? verification?.message ?? layer.reason)
    const reason = hasDetectionScore(raw) ? '' : raw
    return '验证未通过' + (reason ? '。' + reason : '。请联系数据负责人核对结果。')
  }
}

function safeMessage(message: string, state: TaskState, truth?: boolean) {
  if (state === 'complete' && truth) return message
  return hasDetectionScore(message) ? '' : message
}

function inspect(data: unknown, id: string, target: Target, requireFile = false) {
  if (!object(data)) throw new ApiError('无法识别任务响应，请与后端核对格式。')
  checkTask(envelope(data), id)
  const layers = taskLayers(data)
  let fileConfirmed = false
  let sheetConfirmed = target.sheetIndex === undefined
  for (const layer of layers) {
    if (layer.task_id != null) checkTask(layer, id)
    for (const source of [layer, layer.request].filter(object)) {
      if (source.case_id != null && String(source.case_id) !== target.caseId) {
        throw new CaseMismatch(String(source.case_id))
      }
      if ((source.dataset_id != null && source.dataset_id !== target.datasetId) ||
        (target.datasetId && source.sheet_index != null && source.sheet_index !== target.sheetIndex)) {
        throw new ApiError('任务与当前文件或工作表不一致，请重新核对。')
      }
      if (source.dataset_id != null) fileConfirmed = true
      if (source.sheet_index != null) sheetConfirmed = true
    }
  }
  if (requireFile && target.datasetId && (!fileConfirmed || !sheetConfirmed)) {
    throw new ApiError('缺少文件或工作表编号，无法确认结果来源。')
  }
  if (!matchesTaskDetails(layers, { ...target, id })) {
    throw new ApiError('结果明细与当前任务、案例、文件或工作表来源不一致，已停止显示。')
  }
  const failure = layers.map(rejection).find(Boolean)
  const statuses = layers.map(stateOf)
  const state: TaskState = failure ? 'failed' : (['failed', 'running', 'queued', 'review', 'complete'] as const)
    .find(item => statuses.includes(item)) ?? 'unknown'
  return { data, layers, state, failure }
}

export async function submit(input: TaskRequest, signal: AbortSignal) {
  const rate = input.params?.missing_rate
  if (rate !== undefined && !missingRates.includes(rate)) throw new ApiError(rateHint, 422)
  const response = await request('/api/tasks', { signal, method: 'POST', body: input })
  const data = object(response) ? envelope(response) : {}
  const value = data.task_id ?? data.id ?? response
  const id = typeof value === 'number' && Number.isSafeInteger(value) ? String(value) : value
  if (!validId(id)) throw new ApiError('响应中没有可识别的任务编号。')
  return id
}

export async function progress(id: string, signal: AbortSignal, target: Target) {
  return progressOf(await request('/api/tasks/' + pathId(id), { signal }), id, target)
}
// Keep only the explicit task target. Never use the current form or a nested algorithm's mode.
function taskMode(layers: JsonObject[]): TaskRequest['mode'] | undefined {
  const mode = layers.map(layer => layer.request).find(object)?.mode ?? layers[0]?.mode
  if (mode === 'diagnose' || mode === 'anomaly' || mode === 'completion' || mode === 'governance') return mode
}
export type ReportLinks = Partial<Record<ReportFormat, string>>
export function reportPath(id: string, format: ReportFormat) {
  return '/api/tasks/' + pathId(id) + '/report?format=' + format
}
// Excel is an optional artifact. Only accept the exact relative URL issued for this task.
export function excelAddress(id: string, value: unknown) {
  if (typeof value === 'string' && value === reportPath(id, 'xlsx')) return value
}
function controlledCompletion(layers: JsonObject[]) {
  return layers.some(layer => layer.mode === 'controlled_completion' ||
    (object(layer.request) && object(layer.request.params) && layer.request.params.missing_rate != null))
}
export function progressOf(response: unknown, id: string, target: Target) {
  const check = inspect(response, id, target)
  const data = envelope(check.data)
  const truth = groundTruth(check.layers)
  const message = check.failure ?? label(data.message ?? data.description ?? data.detail ?? data.note ?? data.reason)
  return {
    state: check.state, status: label(data.status ?? data.state), stage: label(data.stage ?? data.phase),
    source: label(data.source), truth, failure: check.failure, message: safeMessage(message, check.state, truth),
    mode: taskMode(check.layers), execution: executionOf(check.layers, check.state),
    controlled: controlledCompletion(check.layers), excelUrl: excelAddress(id, data.excel_url),
  }
}

export async function timeline(id: string, signal: AbortSignal, target: Target, update: Awaited<ReturnType<typeof progress>>) {
  const data = await request('/api/tasks/' + pathId(id) + '/timeline', { signal })
  const check = inspect(Array.isArray(data) ? { timeline: data } : data, id, target)
  if (check.state !== 'unknown' && check.state !== update.state) {
    throw new ApiError('时间线与任务状态不一致，请重新查询任务。')
  }
  const summary = executionOf(check.layers, update.state)
  if (!summary.plan.length && !summary.calls.length && !summary.verification.length && !summary.statistics?.length) {
    throw new ApiError('时间线未提供可展示的明细。')
  }
  return resultExecution(check.layers, update.state, update.execution)
}

function emptyEnvelope(data: JsonObject, layers: JsonObject[]) {
  const body = envelope(data)
  if (!Object.keys(body).length) return true
  // A status-only acknowledgement is valid. An explicitly empty envelope is not a result.
  const wrappers = ['result', 'output', 'data']
  if (!wrappers.some(key => key in body)) return false
  return layers.every(layer => Object.entries(layer).every(([key, value]) => {
    if (['task_id', 'id', 'status', 'state', 'case_id', 'request', 'excel_url'].includes(key)) return true
    return wrappers.includes(key) && (value == null || object(value) || (Array.isArray(value) && !value.length))
  }))
}

export async function result(id: string, signal: AbortSignal, target: Target, update: Awaited<ReturnType<typeof progress>>) {
  const check = inspect(await request('/api/tasks/' + pathId(id) + '/result', { signal }), id, target, true)
  if (emptyEnvelope(check.data, check.layers)) {
    throw new ApiError('结果尚未就绪，请稍后重新查询。')
  }
  if (check.state === 'running' || check.state === 'queued') throw new ApiError('任务仍在运行，请稍后重新查询。')
  // Neither endpoint can promote a failed or review-only task to a verified result.
  const state: TaskState = update.state === 'failed' || check.state === 'failed' ? 'failed'
    : update.state === 'review' || check.state === 'review' ? 'review' : update.state
  const failure = check.failure ?? update.failure
  const truth = groundTruth(check.layers, update.truth)
  const message = safeMessage(failure ?? (state === update.state ? update.message : ''), state, truth)
  const safe = state === 'complete' ? publicResult(check.data, truth)
    : { body: diagnosticResult(check.layers, state === 'review'), hiddenMetrics: false }
  const execution = resultExecution(check.layers, state, update.execution)
  const mode = taskMode(check.layers) ?? update.mode
  const controlled = update.controlled || controlledCompletion(check.layers)
  const excelUrl = state === 'complete' ? excelAddress(id, envelope(check.data).excel_url) ?? update.excelUrl : undefined
  return { ...safe, progress: { ...update, state, failure, truth, message, execution, mode, controlled, excelUrl } }
}

interface ReportContext extends Target {
  id: string
  downloads?: ReportLinks
  review: boolean
  truth: boolean | undefined
}

const unsupportedScores = '报告包含无法核实真值的检测指标，请先核对后端报告。'
function checkReport(data: JsonObject, context: ReportContext) {
  if (!Object.keys(data).length) throw new ApiError('报告内容为空。')
  const check = inspect(data, context.id, context, true)
  if (check.state === 'failed' || check.state === 'running' || check.state === 'queued'
    || (!context.review && check.state === 'review')) {
    throw new ApiError('报告未通过验证或状态不一致，请重新查询任务。')
  }
  if (context.review && containsReviewOutput(data)) {
    throw new ApiError('待复核任务只能获取诊断说明，已拒绝包含处理结果的文件。')
  }
  const profile = check.layers.map(v => v.profile ?? v.data_profile).find(object)
  if (check.layers.some(layer => splitDetection(layer) && !reviewPlan(layer, profile, context))) {
    throw new ApiError('报告中的异常分组与预测或缺失明细不一致，请核对后端结果。')
  }
  const truth = context.review ? false : groundTruth(check.layers, context.truth)
  if (publicResult(data, truth).hiddenMetrics) throw new ApiError(unsupportedScores)
}

export async function report(context: ReportContext, format: ReportFormat, signal: AbortSignal) {
  const { id } = context
  if (format === 'xlsx') {
    const url = excelAddress(id, context.downloads?.xlsx)
    if (context.review || !url) throw new ApiError('当前任务没有可下载的 Excel 文件。')
    const file = await request(url, { signal, report: format, timeout: 60000 })
    if (!(file instanceof Blob) || !file.size) throw new ApiError('未收到有效的 Excel 文件。')
    return file
  }
  const path = reportPath(id, format)
  const address = context.downloads ? context.downloads[format] : path
  if (!address || !address.startsWith('/') || address.startsWith('//') || address.includes('\\')) {
    throw new ApiError('报告地址无效，请核对下载信息。')
  }
  const url = new URL(address, 'https://local.invalid')
  if (url.pathname !== path.split('?')[0] || url.searchParams.get('format') !== format) {
    throw new ApiError('报告地址与任务或格式不匹配。')
  }
  const file = await request(address, { signal, report: format })
  if (!(file instanceof Blob)) throw new ApiError('未收到报告文件。')
  const text = (await file.text()).trim()
  if (!text || /^<(?:!doctype|html)\b/i.test(text)) throw new ApiError('报告文件为空或返回了网页。')
  if (format === 'md') {
    if (file.type.includes('json') || /^\{\s*"(?:detail|error)"\s*:/.test(text)) {
      throw new ApiError('后端没有返回 Markdown 文件，请检查报告是否已就绪。')
    }
    if ((context.review || !context.truth) && hasDetectionScore(text)) throw new ApiError(unsupportedScores)
    // The two-column report has a standalone task ID in the header and no JSON section.
    const heading = text.match(/^# [^\r\n]+\r?\n\r?\n(?:任务 )?([0-9a-f]{32})(?=\s|$)/i)
    if (heading) checkTask({ task_id: heading[1] }, id)
    // A's Markdown embeds the report JSON. Apply the same checks before preview and download.
    const blocks = [...text.matchAll(/^(~{3,}|\x60{3,})json[ \t]*\r?\n([\s\S]*?)^\1[ \t]*\r?$/gim)]
    if (!blocks.length && context.datasetId) throw new ApiError('报告缺少文件来源，无法核对工作表。')
    for (const block of blocks) {
      let embedded: unknown
      try { embedded = JSON.parse(block[2]!) } catch { throw new ApiError('报告内的 JSON 无法解析。') }
      if (!object(embedded)) throw new ApiError('无法核对报告内的任务信息。')
      checkReport(embedded, context)
    }
  } else {
    let data: unknown
    try { data = JSON.parse(text) } catch { throw new ApiError('报告没有返回有效的 JSON 数据。') }
    if ((!object(data) && !Array.isArray(data)) || (object(data) && (data.ok === false
      || (Object.keys(data).length === 1 && ('detail' in data || 'error' in data))))) {
      throw new ApiError('报告内容异常，请检查任务状态。')
    }
    if (object(data)) checkReport(data, context)
    else if (Array.isArray(data)) {
      if (!data.length || !data.every(object)) throw new ApiError('报告内容异常，请检查任务状态。')
      for (const item of data) checkReport(item, context)
    }
  }
  return file
}

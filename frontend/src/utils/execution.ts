import { object, type JsonObject } from '../api/http'
import type { Execution, ExecutionEvent, EventStatus } from '../types/diagnosis'
import type { TaskState } from '../api/tasks'
import { publicText, hasDetectionScore } from './taskResults'

const statuses = new Map<string, EventStatus>([
  ...['done', 'complete', 'completed', 'success', 'succeeded', 'passed', 'verified'].map(s => [s, 'done'] as const),
  ...['failed', 'failure', 'error', 'rejected', 'invalid'].map(s => [s, 'failed'] as const),
  ...['running', 'started', 'executing', 'in_progress', 'processing'].map(s => [s, 'running'] as const),
  ...['queued', 'waiting', 'pending'].map(s => [s, 'queued'] as const),
  ['review', 'review'], ['needs_review', 'review'], ['pending_review', 'review'],
  ['skipped', 'skipped'], ['cancelled', 'skipped'], ['canceled', 'skipped'],
])

function text(value: unknown) {
  const valueText = publicText(value)
  return hasDetectionScore(valueText) ? '' : valueText.slice(0, 500)
}
function inputSummary(value: unknown) {
  if (!object(value)) return text(value)
  // Accept named, short task options only. Never serialize arbitrary arguments.
  const fields = ['case_id', 'mode', 'method', 'algorithm', 'field', 'column', 'row_count', 'threshold', 'seed', 'missing_rate']
  return fields.filter(key => text(value[key])).map(key => key + ' = ' + text(value[key])).join(' · ')
}
function duration(data: JsonObject) {
  const ms = data.duration_ms ?? data.elapsed_ms
  if (typeof ms === 'number' && Number.isFinite(ms) && ms >= 0) return ms < 1000 ? ms + ' 毫秒' : ms / 1000 + ' 秒'
  const seconds = data.duration_seconds
  if (typeof seconds === 'number' && Number.isFinite(seconds) && seconds >= 0) return seconds + ' 秒'
}

function event(value: unknown, group: keyof Execution, limited: boolean): ExecutionEvent | undefined {
  const entry: JsonObject = object(value) ? value : { title: text(value) }
  const plan = group === 'plan'
  const verification = group === 'verification'
  const tool = text(entry.tool ?? entry.tool_name)
  const title = text(entry.title ?? entry.name ?? entry.stage ?? entry.step ?? entry.action ?? entry.stage_name)
  const detail = text(entry.description ?? entry.summary ?? entry.message ?? entry.content)
  const statusText = text(entry.status ?? entry.state).toLowerCase().replaceAll('-', '_')
  let status: EventStatus = plan ? 'planned' : statuses.get(statusText) ?? 'unknown'
  if (verification && entry.passed === false) status = 'failed'
  if (verification && status !== 'failed' && status !== 'review' &&
    (entry.passed === true || ['passed', 'verified'].includes(statusText))) status = 'passed'
  const error = text(entry.failure_reason ?? entry.error_message ?? entry.error ?? (status === 'failed' ? entry.reason : undefined))
  const conclusion = verification ? text(entry.conclusion ?? (status !== 'failed' ? entry.reason : undefined)) : ''
  if (!(title || tool || detail || error || conclusion || (verification && status !== 'unknown'))) return
  return {
    title: title || tool || (verification ? '验证结果' : plan ? '计划步骤' : '执行步骤'),
    detail: limited && !verification ? undefined : detail,
    tool, status, duration: plan ? undefined : duration(entry),
    inputs: limited ? undefined : inputSummary(entry.input_summary ?? entry.params_summary ?? entry.params),
    conclusion, error: plan ? undefined : error,
  }
}

function entries(value: unknown): unknown[] {
  if (Array.isArray(value)) return value
  if (object(value) && Array.isArray(value.steps)) return value.steps
  return value == null ? [] : [value]
}

// The normal task endpoints may expose a curated summary. Never request or
// traverse raw traces, model messages, tool output or unstructured log files.
export function executionOf(layers: JsonObject[], state: TaskState): Execution {
  const sources = layers.flatMap(layer => [layer, layer.execution, layer.diagnosis, layer.timeline].filter(object))
  function first(...keys: string[]) {
    for (const source of sources) {
      for (const key of keys) if (source[key] != null) return source[key]
    }
  }
  const limited = state === 'review' || state === 'failed' || state === 'unknown'
  const plan = [...entries(first('plan', 'agent_plan', 'planning'))]
  if (!plan.length) for (const round of entries(first('rounds')).filter(object)) {
    plan.push(...entries(round.plan).filter(object))
  }
  const calls: unknown[] = []
  const verification = first('verification')
  const checks = [...entries(typeof verification === 'boolean' ? { passed: verification } : verification)]
  const execution = first('execution')
  const timeline = first('timeline')
  const actual = entries(first('executions')).filter(object)
  const tools = entries(first('tools')).filter(object)
  for (const call of actual) {
    if (object(call.verification)) checks.push({ ...call.verification, tool: call.tool })
  }
  for (const tool of tools) {
    if (typeof tool.passed === 'boolean') checks.push({ passed: tool.passed, tool: tool.tool })
  }
  const history = first('tool_calls', 'execution_steps', 'executions', 'events', 'stages', 'execution_log', 'steps')
    ?? (Array.isArray(timeline) ? timeline : undefined)
    ?? (Array.isArray(execution) ? execution : undefined)
  for (const step of entries(history)) {
    // Free-form log lines may be raw console output. Only read structured steps.
    if (!object(step)) continue
    const type = text(step.kind ?? step.type ?? step.phase).toLowerCase()
    if (['plan', 'planning', 'model_plan'].includes(type)) plan.push(step)
    else if (['verify', 'verification', 'validation'].includes(type)) checks.push(step)
    else calls.push(step)
  }
  const explicit = first('verification_status')
  if (!actual.length) calls.push(...tools)
  if (!checks.length && explicit) checks.push({ status: explicit, reason: first('reason') })
  function adapt(items: unknown[], group: keyof Execution) {
    return items.map(item => event(item, group, limited)).filter(item => item !== undefined)
  }
  const stats = first('tool_stats', 'tool_counts')
  const counts: JsonObject[] = Array.isArray(stats) ? stats.filter(object)
    : object(stats) ? Object.entries(stats).map(([tool, value]) => ({ tool, count: object(value) ? value.count : value })) : []
  const statistics = counts.flatMap(item => {
    const tool = text(item.tool ?? item.name ?? item.tool_name)
    const count = item.count ?? item.call_count
    return tool && typeof count === 'number' && Number.isSafeInteger(count) && count >= 0 ? [{ tool, count }] : []
  })
  // Flattening only the available checks loses which retry they belong to.
  const missingFinalVerification = actual.some(call => object(call.verification)) && !object(actual.at(-1)?.verification)
  return { statistics, missingFinalVerification, plan: adapt(plan, 'plan'), calls: adapt(calls, 'calls'),
    verification: adapt(checks, 'verification').filter(step => !limited || step.status !== 'passed') }
}

export function resultExecution(layers: JsonObject[], state: TaskState, prior: Execution): Execution {
  const current = executionOf(layers, state)
  if (!current.calls.length && !current.verification.length) current.missingFinalVerification = prior.missingFinalVerification
  if (!current.statistics?.length) current.statistics = prior.statistics
  for (const key of ['plan', 'calls', 'verification'] as const) {
    if (current[key].length === 0) current[key] = prior[key]
    if (state !== 'complete') {
      current[key] = current[key].map(step => ({ ...step, inputs: undefined, detail: key === 'verification' ? step.detail : undefined }))
    }
  }
  // A later response cannot erase a failed progress verification.
  if (prior.verification.some(step => step.status === 'failed')) current.verification = prior.verification
  if (state !== 'complete') {
    current.verification = current.verification.filter(step => step.status !== 'passed')
  }
  return current
}

import type { Result } from '../types/governance'
import type { TaskState } from '../api/tasks'
import type { JsonObject } from '../api/http'
import type { Message } from '../api/stream'
import type { Execution } from '../types/diagnosis'
import type { ReviewCounts } from './reviewCounts'

export interface FlowStep {
  state: 'idle' | 'running' | 'warn' | 'done' | 'error'
  label: string
  detail: string
  summary?: string
  checks?: ReviewCounts
  to?: string
}
const destinations = ['/diagnosis', '/diagnosis?tab=anomalies', '/experiments', undefined, '/reports']
const notes = [
  '读取当前数据，检查缺失值、重复标识与字段质量。',
  '保留原始观测值并标记疑似异常，异常标记不会直接触发补全。',
  '只处理缺失位置。没有缺失值时跳过，不覆盖已观测到的数值。',
  '核对执行结果和验证结论。',
  '汇总各阶段结果、未完成项和复核建议，生成治理报告。',
]

export function sampleSteps(stage: number | null, progress: string, result?: Result): FlowStep[] {
  return notes.map((detail, i) => {
    if (progress === 'completed' && result) {
      const n = result.detectors[1].indices.length
      if (i === 2 && !result.missing.length) return { state: 'idle', label: '已跳过', detail: '当前样例没有缺失值。' }
      const labels = [result.table.rows.length + ' 行已诊断', n + ' 行疑似异常', result.missing.length + ' 处已补全', '已验证', '可查看']
      const details = ['缺失 ' + result.missing.length + ' 处，重复标识 ' + result.duplicates + ' 项。',
        '四分位距法标记 ' + n + ' 行，仅供复核。', '对比均值和中位数补全，保留原始记录。', '使用合成参考值核对补全偏差和异常标记。', '本地综合报告已就绪，可在治理报告页预览与下载。']
      const summary = [result.issues.length + ' 项问题', '四分位距法', '均值与中位数', '合成参考值', '本地预演 · TXT']
      return { state: i === 1 && n ? 'warn' : 'done', label: labels[i], summary: summary[i], detail: details[i], to: destinations[i] }
    }
    if (stage === i && progress === 'failed') return { state: 'error', label: '预演失败', detail }
    if (stage === i) return { state: 'running', label: progress === 'idle' ? '分步讲解' : '执行中', detail }
    if (stage !== null && stage > i && progress !== 'idle') return { state: 'done', label: '已预演', detail }
    return { state: 'idle', label: stage === null ? ['检查数据质量', '定位可疑记录', '仅填补空值', '验证处理结果', '汇总治理结论'][i] : '等待预演', detail }
  })
}

const tools = ['run_rule_checks', 'run_anomaly', 'run_completion']
const targets = ['diagnose', 'anomaly', 'completion']
const labels = ['规则检查', '异常检测', '缺失补全']
interface Signals {
  messages?: Message[]
  execution?: Execution
  mode?: string
  polling?: boolean
  canReport?: boolean
  downloads?: boolean
}

// A connection carries multiple messages. A plan names a proposed tool, never a call.
function stageOf(card: Message) {
  if (card.stage === 'report') return 4
  if (card.stage === 'analysis') return 0
  if (card.stage === 'verification') return 3
  if (card.stage === 'execution') return tools.findIndex(tool => tool === card.data.tool)
  return -1
}

function verdict({ messages = [], execution }: Signals): FlowStep | undefined {
  const card = messages.filter(item => item.stage === 'verification').at(-1)
  const check = execution?.verification.at(-1)
  const call = messages.filter(item => item.stage === 'execution').at(-1)
  const latest = execution?.calls.at(-1)
  if ((!card && execution?.missingFinalVerification) ||
      (card && call && (call.index > card.index || card.round !== call.round)) ||
      (check?.tool && latest?.tool && check.tool !== latest.tool)) {
    return { state: 'warn', label: '末轮待确认', detail: '最后一次工具调用没有匹配的验证结论，请核对执行过程。' }
  }
  const refused = check?.status === 'failed' || check?.status === 'review' || card?.data.passed === false ||
    (card && ['failed', 'rejected', 'needs_review'].includes(card.status))
  if (refused) return { state: 'warn', label: '验证需核对', detail: '存在未通过的验证，请核对执行过程。' }
  const passed = card?.status === 'completed' && card.data.passed === true
  if (!passed && check?.status !== 'passed') return
  const name = labels[tools.findIndex(tool => tool === (passed ? call?.data.tool : check?.tool))]
  return {
    state: 'done', label: name ? name + '通过' : '验证已通过',
    detail: name ? '最后一次验证通过的工具为' + name + '。其他阶段以各自的执行记录为准。'
      : '后端明确返回了通过结论，请在治理消息或执行过程中核对验证范围。',
    to: check ? '/diagnosis?tab=execution' : undefined,
  }
}

export function remoteSteps(layers: JsonObject[], phase?: string, status?: TaskState, paused = false, signals: Signals = {}): FlowStep[] {
  const sources = status === 'complete' ? layers : []
  const last = signals.messages?.at(-1)
  const streaming = !status && (signals.polling || paused)
  const target = targets.indexOf(signals.mode ?? '')
  const matches = [/^(diagnose|diagnosis|数据诊断|智能诊断)$/, /^(anomaly|outlier|异常检测)$/,
    /^(completion|impute|缺失补全)$/, /^(verify|verification|结果验证)$/, /^(report|reporting|生成报告)$/]
  const keys = [['profile','diagnosis','issues','findings'], ['anomaly','anomalies','predictions','scores'],
    ['completion','imputation','imputed_cells','prediction'], ['verification','validation','verified']]
  return notes.map((detail, i) => {
    const active = matches[i].test(phase?.toLowerCase() ?? '') ||
      (last?.status === 'running' && stageOf(last) === i && streaming) ||
      (last?.status === 'failed' && stageOf(last) === i && status === 'failed')
    if (active && status === 'failed') return { state: 'error', label: '执行失败', detail: '此阶段失败，查看任务进度中的原因。' }
    if (active && (status === 'running' || streaming)) {
      return { state: paused ? 'idle' : 'running', label: paused ? '暂停查询' : '执行中', detail }
    }
    if (i === 4) {
      const report = signals.messages?.filter(item => item.stage === 'report').at(-1)
      if (status === 'failed' || report?.status === 'failed') return { state: 'error', label: '报告不可用', detail: '任务或报告生成失败，请查看任务进度。' }
      if (status === 'review') return { state: 'warn', label: signals.canReport ? '复核说明' : '等待复核', detail: '仅在后端提供复核说明时开放下载。', to: signals.canReport ? '/reports' : undefined }
      if (status === 'complete' && signals.canReport) {
        return signals.downloads && report?.status === 'completed'
          ? { state: 'done', label: '报告已就绪', detail: '已收到后端报告入口，下载时将再次校验当前任务。', to: '/reports' }
          : { state: 'idle', label: '可查询报告', detail: '可按任务编号查询后端报告，是否就绪以实际读取结果为准。', to: '/reports' }
      }
      if (streaming && report) return { state: 'idle', label: '等待确认', detail: '已收到报告消息，等待任务结束。' }
      return { state: 'idle', label: status === 'complete' ? '未提供报告' : '等待返回', detail }
    }
    if (status === 'review' && (active || i === 3 || target === i)) return { state: 'warn', label: i === 3 ? '阶段待复核' : '需人工核查', detail: '仅开放诊断依据，暂不展示未经验证的处理结果。' }
    if (i === 3 && status === 'complete') {
      if (sources.some(layer => layer.verified === false || layer.verification === false)) {
        return { state: 'warn', label: '验证需核对', detail: '后端返回未通过的验证标记，请核对执行过程。', to: '/diagnosis?tab=execution' }
      }
      const step = verdict(signals)
      if (step) return step
    }
    if (streaming && signals.messages?.some(card => stageOf(card) === i && card.status === 'completed')) {
      return { state: 'idle', label: '已收到消息', detail: '已收到阶段消息，等待任务结束后核对结果。' }
    }
    const payload = sources.flatMap(layer => keys[i].map(key => layer[key])).filter(item => item != null)
    const call = signals.execution?.calls.filter(step => step.tool && step.tool === tools[i]).at(-1)
    if (status === 'complete' && (call?.status === 'failed' || call?.status === 'review')) {
      return call.status === 'failed'
        ? { state: 'error', label: '执行失败', detail: '本阶段最后一次调用失败，请核对执行记录。', to: '/diagnosis?tab=execution' }
        : { state: 'warn', label: '需人工核查', detail: '本阶段最后一次调用需要复核。', to: '/diagnosis?tab=execution' }
    }
    const skipped = payload.find(item => typeof item === 'object' && item && 'status' in item && item.status === 'skipped')
    if (skipped || (status === 'complete' && call?.status === 'skipped')) {
      return { state: 'idle', label: '已跳过', detail: typeof skipped === 'object' && 'reason' in skipped && typeof skipped.reason === 'string' ? skipped.reason : '后端已标记跳过。具体原因请查看执行过程。' }
    }
    const executed = signals.messages?.filter(card => card.stage === 'execution' && stageOf(card) === i).at(-1)?.status === 'completed'
    if (status === 'complete' && i < 3 && (call?.status === 'done' || (!call && executed))) {
      return { state: 'done', label: '已执行', detail: '后端已执行' + labels[i] + '。验证结论单独展示。', to: destinations[i] }
    }
    if (payload.length) {
      if (i === 0 && !call && !executed && target > 0) {
        return { state: 'idle', label: '有分析数据', detail: '返回了画像或问题信息，未确认执行规则检查工具。', to: destinations[i] }
      }
      if (i === 3) {
        if (sources.some(layer => layer.verified === true || layer.verification === true)) {
          return { state: 'done', label: '验证已通过', detail: '后端返回通过标记，未说明逐项校验范围。', to: '/diagnosis?tab=execution' }
        }
        return { state: 'idle', label: '有验证信息', detail: '尚未取得明确的通过结论，请核对执行过程。', to: '/diagnosis?tab=execution' }
      }
      return { state: 'done', label: '有返回结果', detail: '任务返回了本阶段相关数据，具体结论以任务结果为准。', to: destinations[i] }
    }
    const ended = status === 'complete' || status === 'failed' || status === 'review'
    if (ended && target >= 0 && i !== target && (i === 1 || i === 2)) {
      return { state: 'idle', label: '非本次目标', detail: '本次任务目标是' + labels[target] + '，未收到' + labels[i] + '的执行结果。' }
    }
    return { state: 'idle', label: ended ? '未提供结果' : '等待返回', detail }
  })
}

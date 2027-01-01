import type { JsonObject } from '../api/http'
import { object } from '../api/http'
import type { progressOf, Target } from '../api/tasks'
import { matchesHistorySource, type HistoryBatch, type SavedResult } from './resultHistory'
import { publicText, taskLayers } from './taskResults'
import { realCompletion } from './completion'
import { dcaSamples, sampleWarnings } from './dcaSamples'
import { reviewPlan, reviewText, splitDetection } from './reviewCounts'

function detectionSummary(detection: JsonObject, profile?: JsonObject) {
  const plan = reviewPlan(detection, profile)
  if (plan) return reviewText(plan.counts)
  if (plan === null) return '核查统计待确认'
  const counts = detection.summary
  if (object(counts) && Number.isSafeInteger(counts.alert_count) && Number.isSafeInteger(counts.total_rows)) {
    return '标记 ' + counts.alert_count + ' / ' + counts.total_rows + ' 行'
  }
  return ''
}

// Existing exports and browser archives may predate review_count support.
// Update the displayed summary only, preserving the original download.
export function legacySummary(record: SavedResult) {
  if (record.kind !== 'remote') return record.summary
  if (!matchesHistorySource(record)) return '历史明细来源不一致'
  const layers = taskLayers(record.body)
  const detection = layers.find(splitDetection) ?? layers.find(item => Array.isArray(item.predictions))
  if (!detection) return record.summary
  const text = detectionSummary(detection, layers.map(layer => layer.profile ?? layer.data_profile).find(object))
  if (splitDetection(detection) && text) return [text, ...record.summary.split(' · ').slice(1)].join(' · ')
  return text ? record.summary.replace(/^标记 \d+ \/ \d+ 行/, text) : record.summary
}

export function presetHistory(backend: string): HistoryBatch | undefined {
  const path = document.querySelector<HTMLMetaElement>('meta[name="da-history"]')?.content
  if (!path || !/^\/assets\/da-history-[a-f0-9]{64}\.json$/.test(path)) return
  const samples = dcaSamples()
  return {
    path,
    async load() {
      const response = await fetch(path, {
        mode: 'same-origin', redirect: 'error', credentials: 'omit', cache: 'no-store', signal: AbortSignal.timeout(20000),
      })
      if (!response.ok) throw Error('历史结果下载失败')
      const data = await response.json()
      if (data?.backend !== backend || !Array.isArray(data.records) || !data.records.length) throw Error('历史结果来源不符')
      const ids = new Set<string>()
      for (const entry of data.records) {
        const sample = samples.find(item => item.id === entry?.target?.datasetId)
        const body = entry?.body
        const result = body?.result
        if (!sample || entry.kind !== 'remote' || entry.target.caseId !== '' || entry.target.sheetIndex != null ||
          typeof entry.id !== 'string' || !/^[a-f0-9]{32}$/.test(entry.id) || ids.has(entry.id) ||
          !Number.isSafeInteger(entry.savedAt) || entry.savedAt <= 0 || entry.savedAt > 8640000000000000 ||
          typeof entry.name !== 'string' || typeof entry.summary !== 'string' || body?.task_id !== entry.id ||
          body.source !== 'upload' || body.status !== 'succeeded' || body.profile?.file !== sample.filename ||
          body.profile.rows !== sample.rows || result?.status !== 'succeeded' ||
          !matchesHistorySource(entry)) throw Error('历史结果与预置案例不符')
        const verified = entry.mode === 'anomaly' && (result.source === 'D' || (result.source == null && splitDetection(result))) &&
          reviewPlan(result, body.profile) !== null && result.verified === true &&
          Array.isArray(result.predictions) && result.predictions.length === sample.rows
        const filled = entry.mode === 'completion' && result.source === 'C' && result.mode === 'real_completion' &&
          result.validation?.shape_preserved === true && result.validation.observed_values_preserved === true &&
          result.validation.predictions_finite === true && Array.isArray(result.imputed_cells) &&
          result.imputed_cells.length === result.imputed_cell_count && realCompletion(body)?.error === ''
        if (!verified && !filled) throw Error('历史结果未通过验证')
        ids.add(entry.id)
      }
      return data.records
    },
  }
}

export function completionDetails(body: JsonObject, datasetId?: string) {
  const details = realCompletion(body)
  if (!details) return
  const sample = dcaSamples().find(item => item.id === datasetId)
  const warnings = sample && !details.error ? sampleWarnings(taskLayers(body), sample.filename) : []
  return { ...details, warnings }
}

// Called only with the source-checked, filtered body from api/tasks.result.
// Do not persist SSE cards, the request form, uploads or report URLs.
export function savedTask(job: Target & { id: string }, name: string, body: JsonObject,
  progress: ReturnType<typeof progressOf>): SavedResult {
  const { caseId, datasetId, sheetIndex } = job
  const layers = taskLayers(body)
  const completed = layers.flatMap(layer => [layer, layer.completion, layer.imputation]).filter(object)
    .find(item => item.mode === 'real_completion' || item.imputed_cell_count != null || Array.isArray(item.imputed_cells))
  const detection = layers.find(splitDetection) ?? layers.find(item => Array.isArray(item.predictions) || item.anomaly || item.anomalies)
  const mode = progress.controlled ? 'controlled' : progress.mode ??
    (completed && detection ? 'governance' : completed ? 'completion' : detection ? 'anomaly' : 'other')
  const summary: string[] = []
  const profile = layers.map(layer => layer.profile ?? layer.data_profile).find(object)
  const checked = detection && detectionSummary(detection, profile)
  if (checked) summary.push(checked)
  if (Number.isSafeInteger(completed?.imputed_cell_count)) {
    summary.push((progress.controlled ? '预测 ' : '补全 ') + completed?.imputed_cell_count + ' 处')
  }
  if (!summary.length && Number.isSafeInteger(profile?.row_count ?? profile?.rows)) {
    summary.push('共 ' + (profile?.row_count ?? profile?.rows) + ' 行')
  }
  const source = publicText(name) || publicText(profile?.file) || caseId || '上传文件'
  const filtered = JSON.parse(JSON.stringify(body, (key, value) =>
    /^(?:goal|user_goal|excel_url|downloads|access_key|credential[s]?|cookie|session_id|authorization)$/i.test(key)
      ? undefined : value))
  return {
    kind: 'remote', id: job.id, savedAt: Date.now(), mode, truth: progress.truth,
    name: source, target: { caseId, datasetId, sheetIndex }, summary: summary.join(' · '), body: filtered,
  }
}

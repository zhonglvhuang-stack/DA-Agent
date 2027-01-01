import { object, publicText, type JsonObject } from './json'
import { sourceMatcher, type TaskSource } from './detailSource'

export type ReviewPriority = 'high' | 'review'
export interface ReviewCounts {
  total: number
  review: number // Union of all rows with findings, including missing-only rows.
  high: number
  ordinary: number
  split?: {
    missingOnly: number, missingRows: number, missingCells: number,
    missingHigh: number, missingOrdinary: number, unflagged: number
  }
}
export interface ReviewPlan {
  counts: ReviewCounts
  priorities: Map<string, ReviewPriority>
  file?: string
  missing?: Map<string, Set<string>>
  findings?: JsonObject[]
}

export function splitDetection(result: JsonObject) {
  // Standalone D reports do not carry A's source tag. Older generic plots also
  // accept an "anomalies" array, which by itself does not imply this contract.
  return 'review_candidates' in result ||
    (Array.isArray(result.predictions) && ('missing_values' in result ||
      (object(result.summary) && ('anomaly_count' in result.summary || 'statistical_review_count' in result.summary))))
}

const count = (n: unknown): n is number => typeof n === 'number' && Number.isSafeInteger(n) && n >= 0

// Execution messages may contain just the summary. Validate the partition
// here, then independently check it against the three lists in reviewPlan.
function splitCounts(s: JsonObject): ReviewCounts | undefined {
  const { total_rows: total, anomaly_count: high, statistical_review_count: ordinary,
    missing_only_count: missingOnly, missing_rows: missingRows, missing_cells: missingCells,
    missing_and_anomaly_count: missingHigh, missing_and_review_count: missingOrdinary,
    unflagged_count: unflagged } = s
  if (!count(total) || !total || !count(high) || !count(ordinary) || !count(missingOnly) ||
    !count(missingRows) || !count(missingCells) || !count(missingHigh) ||
    !count(missingOrdinary) || !count(unflagged)) return
  const review = total - unflagged
  if (high + ordinary + missingOnly !== review || missingHigh > high || missingOrdinary > ordinary ||
    missingOnly + missingHigh + missingOrdinary !== missingRows || missingRows > missingCells ||
    ('alert_count' in s && s.alert_count !== high) || ('review_count' in s && s.review_count !== review) ||
    (!missingRows && missingCells) || ('anomaly_rate' in s && (typeof s.anomaly_rate !== 'number' ||
      !Number.isFinite(s.anomaly_rate) || s.anomaly_rate < 0 || s.anomaly_rate > 1 ||
      Math.abs(s.anomaly_rate - high / total) > 1e-9))) return
  return { total, high, ordinary, review, split: { missingOnly, missingRows, missingCells, missingHigh, missingOrdinary, unflagged } }
}

export function reviewCounts(value: unknown): ReviewCounts | undefined {
  if (!object(value)) return
  if ('statistical_review_count' in value || 'anomaly_count' in value) return splitCounts(value)
  const { total_rows: total, review_count: review, alert_count: high } = value
  if (typeof total !== 'number' || typeof review !== 'number' || typeof high !== 'number' ||
    ![total, review, high].every(Number.isSafeInteger) || high < 0 || high > review || review > total) return
  if (Object.hasOwn(value, 'ordinary_count') && value.ordinary_count !== review - high) return
  return { total, review, high, ordinary: review - high }
}

export function reviewText(c: ReviewCounts) {
  if (c.split) return '共 ' + c.total + ' 行，预测异常 ' + c.high + ' 行，普通复核 ' + c.ordinary
    + ' 行，仅缺失 ' + c.split.missingOnly + ' 行，未标记 ' + c.split.unflagged + ' 行'
  return '共 ' + c.total + ' 行，待核查 ' + c.review + ' 行（优先核查 ' + c.high + ' 行，普通核查 ' + c.ordinary + ' 行）'
}

// A positive prediction marks the priority subset. Only explicit, matching
// review evidence can distinguish ordinary checks from the remaining rows.
// undefined = older protocol, null = conflicting or incomplete breakdown.
export function reviewPlan(result: JsonObject, profile?: JsonObject, task?: TaskSource): ReviewPlan | null | undefined {
  const split = splitDetection(result)
  if (!split && (!object(result.summary) || !Object.hasOwn(result.summary, 'review_count'))) return
  if (!object(result.summary)) return null
  const { summary, predictions } = result
  const totals = [profile?.row_count, profile?.total_rows, profile?.n_rows, profile?.rows]
  if (totals.some(n => typeof n === 'number' && n !== summary.total_rows) || result.verified !== true ||
    result.status !== 'succeeded' || !Array.isArray(predictions) || predictions.length !== summary.total_rows) return null
  const filenames = new Set<string>()
  const matches = sourceMatcher(task)
  let consistent = true
  function includeSource(row?: JsonObject) {
    if (!row) return
    if (!matches(row)) consistent = false
    for (const key of ['file', 'source_file', 'filename', 'file_name']) {
      const name = publicText(row[key])
      if (name) filenames.add(name)
    }
  }
  includeSource(profile)
  includeSource(result)
  if (object(result.request)) includeSource(result.request)
  const labels = new Map<string, JsonObject>()
  let alerts = 0
  for (const point of predictions) {
    if (!object(point)) return null
    includeSource(point)
    const id = publicText(point.row_id)
    const label = point.predicted_label
    if (!id || labels.has(id) || !Number.isFinite(point.score) || (label !== 1 && label !== 0)) return null
    labels.set(id, point)
    alerts += label
  }
  const priorities = new Map<string, ReviewPriority>()
  if (split) {
    const { anomalies, review_candidates: reviews, missing_values: cells } = result
    if (!Array.isArray(anomalies) || !Array.isArray(reviews) || !Array.isArray(cells) ||
      anomalies.length !== alerts || summary.anomaly_count !== alerts || summary.statistical_review_count !== reviews.length) return null
    const findings: JsonObject[] = []
    for (const [group, priority] of [[anomalies, 'high'], [reviews, 'review']] as const) {
      for (const item of group) {
        if (!object(item)) return null
        includeSource(item)
        const id = publicText(item.row_id)
        const point = labels.get(id)
        if (!point || priorities.has(id) || point.predicted_label !== Number(priority === 'high') ||
          ('priority' in item && item.priority !== priority) || ('score' in item && item.score !== point.score) ||
          item.anomaly_type === 'missing') return null
        if ('additional_evidence' in item) {
          if (!Array.isArray(item.additional_evidence)) return null
          for (const part of item.additional_evidence) {
            if (!object(part) || part.anomaly_type === 'missing' ||
              ('row_id' in part && publicText(part.row_id) !== id)) return null
            includeSource(part)
          }
        }
        priorities.set(id, priority)
        findings.push({ ...item, priority, score: point.score, anomaly_type: publicText(item.anomaly_type) || publicText(item.method) || '未提供原因' })
      }
    }
    const missing = new Map<string, Set<string>>()
    for (const item of cells) {
      if (!object(item) || typeof item.column !== 'string') return null
      includeSource(item)
      const id = publicText(item.row_id)
      const field = publicText(item.column)
      if (!field || !labels.has(id)) return null
      const fields = missing.get(id) ?? new Set<string>()
      if (fields.has(field)) return null
      fields.add(field)
      missing.set(id, fields)
    }
    let missingHigh = 0, missingOrdinary = 0
    for (const id of missing.keys()) {
      if (priorities.get(id) === 'high') missingHigh++
      if (priorities.get(id) === 'review') missingOrdinary++
    }
    const missingOnly = missing.size - missingHigh - missingOrdinary
    const expected = {
      missing_rows: missing.size, missing_cells: cells.length, missing_only_count: missingOnly,
      missing_and_anomaly_count: missingHigh, missing_and_review_count: missingOrdinary,
      unflagged_count: predictions.length - priorities.size - missingOnly,
    }
    if (!consistent || filenames.size > 1 || Object.entries(expected).some(([key, n]) => key in summary && summary[key] !== n)) return null
    const counts = splitCounts({ ...expected, ...summary })
    return counts ? { counts, priorities, missing, findings, file: [...filenames][0] } : null
  }
  const counts = reviewCounts(summary)
  if (!counts || counts.split || alerts !== counts.high || !Array.isArray(result.issues) || result.issues.length !== counts.review) return null
  let high = 0
  for (const item of result.issues) {
    if (!object(item)) return null
    includeSource(item)
    if (Array.isArray(item.additional_evidence)) {
      for (const part of item.additional_evidence) if (object(part)) includeSource(part)
    }
    const id = publicText(item.row_id)
    const priority = item.priority
    if (!id || priorities.has(id) || (priority !== 'high' && priority !== 'review') ||
      labels.get(id)?.predicted_label !== Number(priority === 'high')) return null
    priorities.set(id, priority)
    if (priority === 'high') high++
  }
  return consistent && high === counts.high && filenames.size <= 1 ? { counts, priorities, file: [...filenames][0] } : null
}

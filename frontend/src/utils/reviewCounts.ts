import { object, type JsonObject } from './json'
import { publicText } from './taskResults'

export type ReviewPriority = 'high' | 'review'
export interface ReviewCounts { total: number, review: number, high: number, ordinary: number }

export function reviewCounts(value: unknown): ReviewCounts | undefined {
  if (!object(value)) return
  const { total_rows: total, review_count: review, alert_count: high } = value
  if (typeof total !== 'number' || typeof review !== 'number' || typeof high !== 'number' ||
    ![total, review, high].every(Number.isSafeInteger) || high < 0 || high > review || review > total) return
  if (Object.hasOwn(value, 'ordinary_count') && value.ordinary_count !== review - high) return
  return { total, review, high, ordinary: review - high }
}

export function reviewText(c: ReviewCounts) {
  return '共 ' + c.total + ' 行，待核查 ' + c.review + ' 行（优先核查 ' + c.high + ' 行，普通核查 ' + c.ordinary + ' 行）'
}

// A positive prediction marks the priority subset. Only explicit, matching
// review evidence can distinguish ordinary checks from the remaining rows.
// undefined = older protocol, null = conflicting or incomplete breakdown.
export function reviewPlan(result: JsonObject, profile?: JsonObject) {
  if (!object(result.summary) || !Object.hasOwn(result.summary, 'review_count')) return
  const counts = reviewCounts(result.summary)
  const totals = [profile?.row_count, profile?.total_rows, profile?.n_rows, profile?.rows]
  if (!counts || totals.some(n => typeof n === 'number' && n !== counts.total) || result.verified !== true ||
    result.status !== 'succeeded' || !Array.isArray(result.predictions) || result.predictions.length !== counts.total ||
    !Array.isArray(result.issues) || result.issues.length !== counts.review) return null
  const filenames = new Set<string>()
  function includeSource(row?: JsonObject) {
    for (const key of ['file', 'source_file', 'filename', 'file_name']) {
      const name = publicText(row?.[key])
      if (name) filenames.add(name)
    }
  }
  includeSource(profile)
  includeSource(result)
  const labels = new Map<string, number>()
  let alerts = 0
  for (const point of result.predictions) {
    if (!object(point)) return null
    includeSource(point)
    const id = publicText(point.row_id)
    const label = point.predicted_label
    if (!id || labels.has(id) || !Number.isFinite(point.score) || (label !== 1 && label !== 0)) return null
    labels.set(id, label)
    alerts += label
  }
  if (alerts !== counts.high) return null
  const priorities = new Map<string, ReviewPriority>()
  let high = 0
  for (const item of result.issues) {
    if (!object(item)) return null
    includeSource(item)
    const id = publicText(item.row_id)
    const priority = item.priority
    if (!id || priorities.has(id) || (priority !== 'high' && priority !== 'review') ||
      labels.get(id) !== Number(priority === 'high')) return null
    priorities.set(id, priority)
    if (priority === 'high') high++
  }
  return high === counts.high && filenames.size <= 1 ? { counts, priorities, file: [...filenames][0] } : null
}

import type { ReferenceBand } from '../types/diagnosis'
import { object, publicText, type JsonObject } from './json'

export function numeric(value: unknown): number | undefined {
  if (typeof value === 'string' && /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim())) value = Number(value)
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

export function ruleBand(item: JsonObject): ReferenceBand | undefined {
  const lower = numeric(item.lower_bound ?? item.lower)
  const upper = numeric(item.upper_bound ?? item.upper)
  if (lower == null || upper == null || lower >= upper || !Number.isFinite(upper - lower)) return
  const median = numeric(item.median)
  return { lower, upper, source: 'rule', median: median != null && median >= lower && median <= upper ? median : undefined }
}

// Field summaries refer to the whole file. Never estimate them from the
// currently displayed slice, filtered alerts or a live upload preview.
export function profileBands(profile: JsonObject, file: string) {
  if (!file || !object(profile.numeric_summary)) return
  const fields = new Map<string, ReferenceBand>()
  const total = numeric(profile.row_count ?? profile.rows)
  for (const [field, stats] of Object.entries(profile.numeric_summary)) {
    if (!object(stats) || publicText(field) !== field || !field) continue
    const { count, q1, median, q3 } = stats
    if (typeof count !== 'number' || !Number.isSafeInteger(count) || count < 10 || (total != null && count > total) ||
      typeof q1 !== 'number' || typeof q3 !== 'number' || !Number.isFinite(q1) || !Number.isFinite(q3) || q1 >= q3 ||
      (median != null && (typeof median !== 'number' || !Number.isFinite(median) || median < q1 || median > q3))) continue
    const pad = 1.5 * (q3 - q1)
    const lower = q1 - pad, upper = q3 + pad
    const { min, max } = stats
    const quartiles = typeof min === 'number' && typeof max === 'number' && Number.isFinite(max - min) &&
      min <= q1 && q3 <= max && median != null ? { min, q1, median, q3, max } : undefined
    if (Number.isFinite(upper - lower)) fields.set(field, { lower, upper, median: median ?? undefined, count, source: 'profile', quartiles })
  }
  if (fields.size) return { file, fields }
}

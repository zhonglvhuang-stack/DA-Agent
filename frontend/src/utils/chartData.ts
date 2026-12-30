import type { FieldRate, FillRun, MethodScore, ProfileData, DetectorRun } from '../types/charts'
import type { Result } from '../types/governance'

export function countIssues(names: string[]) {
  const totals = new Map<string, number>()
  for (const name of names) totals.set(name, (totals.get(name) ?? 0) + 1)
  return Array.from(totals, ([name, count]) => ({ name, count }))
}

export function sampleProfile(result: Result, fields: Pick<FieldRate, 'name' | 'missing'>[]): ProfileData {
  const total = result.table.rows.length
  return {
    total, fields: fields.map(({ name, missing }) => ({ name, missing, total, rate: (missing ?? 0) / total })),
    issues: countIssues(result.issues.map(item => item.kind)), fromList: true,
  }
}

export function sampleFills(result: Result): FillRun[] {
  const { rows, valueLabel, unit } = result.table
  return result.fills.map(fill => ({
    field: valueLabel, unit, method: fill.method,
    cells: rows.map(row => ({
      id: String(row.index), before: row.value, after: row.value ?? fill.value, masked: row.value === null,
    })),
  }))
}

export function sampleDetectors(result: Result): DetectorRun[] {
  const { rows, valueLabel, unit } = result.table
  return result.detectors.map(detector => ({
    field: valueLabel, unit, method: detector.method, axis: '观测值',
    points: rows.map(row => ({
      id: String(row.index), value: row.value,
      flagged: row.value === null ? undefined : detector.indices.includes(row.index),
    })),
  }))
}

export function hasErrors(score: MethodScore) {
  return score.mae !== undefined || score.rmse !== undefined
}
export function hasDetection(score: MethodScore) {
  return score.accuracy !== undefined || score.precision !== undefined || score.recall !== undefined || score.f1 !== undefined
}

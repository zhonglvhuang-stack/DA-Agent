import type { Target } from '../api/tasks'
import { object, type JsonObject } from './json'

export type TaskSource = Target & { id: string }
const sourceKeys = ['task_id', 'case_id', 'dataset_id', 'sheet_index']

// Missing and null fields inherit the task envelope. In a standalone D result
// there is no trusted task, but all declared identifiers must still agree.
export function sourceMatcher(task?: TaskSource) {
  const known: JsonObject = task ? {
    task_id: task.id, case_id: task.caseId, dataset_id: task.datasetId, sheet_index: task.sheetIndex,
  } : {}
  return (entry: JsonObject) => {
    for (const key of sourceKeys) {
      let value = entry[key]
      if (value == null) continue
      if (key === 'sheet_index') {
        if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < 0) return false
      } else {
        if (key !== 'dataset_id' && Number.isSafeInteger(value)) value = String(value)
        if (typeof value !== 'string' || !value.trim()) return false
      }
      if (Object.hasOwn(known, key) && value !== known[key]) return false
      if (!task) known[key] = value
    }
    return true
  }
}

// Visit only protocol metadata and result collections. User data in a preview,
// values or original_rows may itself have columns named task_id or case_id.
export function matchesTaskDetails(layers: JsonObject[], task: TaskSource) {
  const matches = sourceMatcher(task)
  function every(value: unknown, check: (entry: JsonObject) => boolean) {
    return Array.isArray(value) ? value.every(row => !object(row) || check(row)) : !object(value) || check(value)
  }
  function evidence(part: JsonObject) {
    return matches(part) && every(part.location, matches) && every(part.locations, matches)
  }
  function detail(row: unknown): boolean {
    if (!object(row)) return true
    return evidence(row) && every(row.additional_evidence, evidence) && every(row.evidence, evidence)
  }
  function collection(value: unknown): boolean {
    // Some SSE collections are keyed by row. Never descend into cell values.
    if (object(value) && !('row_id' in value)) return detail(value) && Object.values(value).every(detail)
    return every(value, detail)
  }
  function detection(value: JsonObject) {
    return detail(value) && [value.points, value.records, value.rows, value.anomalies].every(collection)
  }
  function fillRun(run: JsonObject) {
    return detail(run) && [run.cells, run.changes, run.rows, run.imputed_cells].every(collection)
  }
  function completion(parent: JsonObject) {
    return fillRun(parent) && every(parent.runs, fillRun)
  }
  for (const layer of layers) {
    for (const part of [layer, layer.experiments, layer.experiment, layer.diagnosis]) {
      if (!object(part)) continue
      for (const meta of [part, part.request, part.profile, part.data_profile, part.summary]) {
        if (object(meta) && !matches(meta)) return false
      }
      for (const key of ['predictions', 'review_candidates', 'missing_values', 'issues', 'review_rows',
        'imputed_cells', 'candidate_issues', 'findings', 'evidence', 'groups']) {
        if (!collection(part[key])) return false
      }
      if (part.source === 'D' && !collection(part.rows)) return false
      if (!every(part.anomaly, detection) || !every(part.anomalies, detection)) return false
      if (!every(part.completion, completion) || !every(part.imputation, completion) || !every(part.changes, completion)) return false
    }
  }
  return true
}

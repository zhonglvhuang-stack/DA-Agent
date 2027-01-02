import type { Target } from '../api/tasks'
import type { AlertRow } from './anomalies'
import { object } from './json'
import type { ResultHistory } from './resultHistory'
import { lineLabel } from './datasetFormat'

export const decisions = { confirmed: '确认异常', normal: '确认正常', deferred: '暂缓判断' } as const
export const noteLimit = 500
export type Decision = keyof typeof decisions
export type ReviewFilter = Decision | 'pending' | ''
export interface ReviewTask {
  archive: ResultHistory
  id: string
  target: Target
}
export interface ReviewItem {
  key: string
  decision: Decision
  note: string
  updatedAt: number
}

export function validReview(value: unknown): value is ReviewItem {
  return object(value) && typeof value.key === 'string' && !!value.key &&
    typeof value.decision === 'string' && Object.hasOwn(decisions, value.decision) &&
    typeof value.note === 'string' && value.note.length <= noteLimit &&
    typeof value.updatedAt === 'number' && Number.isSafeInteger(value.updatedAt) &&
    value.updatedAt > 0 && value.updatedAt <= 8640000000000000
}

// One review per located row, independent of the currently selected evidence.
// The old protocol's priority includes rows whose primary issue is missing.
export function reviewable(row: AlertRow) {
  return !row.conflict && !!row.types.length && (!!row.priority || !row.missingFields?.length)
}

export function reviewBucket(target: Target, panel: string, index: number, method?: string, field?: string) {
  return JSON.stringify([target.caseId, target.datasetId, target.sheetIndex, panel, index, method, field])
}

export function manualCounts(rows: AlertRow[], saved: Map<string, ReviewItem>) {
  const counts = { confirmed: 0, normal: 0, deferred: 0, pending: 0 }
  for (const row of rows) counts[saved.get(row.key)?.decision ?? 'pending']++
  return { ...counts, total: rows.length, decided: counts.confirmed + counts.normal }
}

function csvCell(text: string) {
  // Protect spreadsheet readers from executing comments and source labels.
  const safe = /^[\s\u0000-\u001f]*[=@+\-]/.test(text) || /^[\r\n\t]/.test(text) || /^0\d+$/.test(text)
    ? "'" + text : text
  return '"' + safe.replaceAll('"', '""') + '"'
}

// Export only the saved manual annotations in this detector, never the raw
// task, original cells, previews, private connection details or unsaved notes.
export function reviewExport(task: ReviewTask, method: string, rows: AlertRow[], saved: Map<string, ReviewItem>,
  label: (row: AlertRow) => string, format: 'json' | 'csv') {
  const items = rows.flatMap(row => {
    const item = saved.get(row.key)
    if (!item) return []
    return [{
      file: row.file, location: row.line ? lineLabel(row.file) : 'row_id', id: row.id,
      fields: row.fields, detection: label(row), decision: item.decision, conclusion: decisions[item.decision],
      note: item.note, updated_at: new Date(item.updatedAt).toISOString(),
    }]
  })
  const { caseId, datasetId, sheetIndex } = task.target
  if (format === 'json') return JSON.stringify({
    task_id: task.id, case_id: caseId, dataset_id: datasetId, sheet_index: sheetIndex, method,
    summary: manualCounts(rows, saved), reviews: items,
  }, null, 2)
  const header = ['任务编号','案例编号','数据集编号','工作表序号','检测方法','文件','定位方式','行标识','字段','检测状态','人工结论','复核备注','更新时间']
  const csv = items.map(r => [task.id, caseId, datasetId ?? '', String(sheetIndex ?? ''), method,
    r.file, r.location, r.id, r.fields.join('、'), r.detection, r.conclusion, r.note, r.updated_at])
  return '\uFEFF' + [header, ...csv].map(line => line.map(csvCell).join(',')).join('\r\n')
}

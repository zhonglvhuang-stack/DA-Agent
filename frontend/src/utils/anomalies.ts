import type { Diagnosis, Evidence, Finding } from '../types/diagnosis'
import type { DetectorRun } from '../types/charts'
import type { ReviewPriority } from './reviewCounts'
import { indexRecords, locate, unique } from './diagnosis'

export interface AlertRow {
  key: string
  id: string
  file: string
  line: boolean
  fields: string[]
  types: string[]
  issues: Finding[]
  score?: number
  value?: string
  coordinate?: number
  flagged?: boolean
  review: boolean
  priority?: ReviewPriority
  missingFields?: string[]
  conflict?: boolean
  interval?: boolean
}

function scope(file: string, id: string, line: boolean) {
  return JSON.stringify([file, line, id])
}
const isOutlier = (issue: Finding) => /异常|离群|outlier|anomal/i.test(issue.kind)

export function anomalyData(data: Diagnosis, detector?: DetectorRun) {
  const records = indexRecords(data)
  const alerts = new Map<string, AlertRow>()
  const groups: Finding[] = []
  const files = unique([...data.records.map(r => r.file), ...data.issues.flatMap(i => i.locations.map(l => l.file)),
    ...(detector?.points.map(p => p.file ?? '') ?? [])])
  function rowFor(file: string, id: string, line = false) {
    if (!file && files.length === 1) file = files[0]
    const key = scope(file, id, line)
    let row = alerts.get(key)
    if (!row) {
      row = { key, id, file, line, fields: [], types: [], issues: [], review: false }
      alerts.set(key, row)
    }
    return row
  }
  if (data.review) return { rows: [], groups, records, conflicts: 0 }
  const conflicts = new Set<string>()
  const seenPoints = new Set<string>()
  if (detector) for (const point of detector.points) {
    const row = rowFor(point.file ?? '', point.id)
    const coordinate = point.value ?? undefined
    const value = detector.axis === '观测值' ? coordinate : point.observed
    if (seenPoints.has(row.key) && (row.coordinate !== coordinate || row.flagged !== point.flagged ||
        row.value !== value?.toString())) {
      conflicts.add(row.key)
      continue
    }
    seenPoints.add(row.key)
    row.flagged = point.flagged
    row.priority = point.priority
    row.missingFields = point.missingFields
    row.coordinate = coordinate
    row.score = detector.axis === '异常分数' ? coordinate : undefined
    row.value = value?.toString()
    if (detector.field) row.fields = [detector.field]
  }
  for (const issue of data.issues.filter(isOutlier)) {
    for (const part of issue.locations) {
      const byLine = !part.ids.length
      const ids = byLine ? part.lines : part.ids
      if (!ids.length) groups.push({ ...issue, locations: [part] })
      for (const id of ids) {
        if (detector?.checks && (byLine || !alerts.get(scope(part.file || (files.length === 1 ? files[0] : ''), id, false))?.priority)) continue
        const row = rowFor(part.file, id, byLine)
        const one: Evidence = byLine ? { ...part, lines: [id], preview: part.preview?.filter(r => r.line === id) }
          : { ...part, ids: [id], lines: ids.length === 1 ? part.lines : [] }
        // The alert table and its drawer must use the same resolved source.
        row.issues.push({ ...issue, locations: [{ ...one, file: row.file }] })
        row.fields = unique([...row.fields, ...part.fields])
        const kind = issue.title || issue.kind
        row.types = unique([...row.types, kind])
        row.review ||= !!issue.review
        if (issue.signals?.[0]?.kind === 'cadence') row.interval = true
        if (row.fields.length === 1) row.value ??= one.preview?.[0]?.values[row.fields[0]] ?? (row.interval ? undefined : issue.actual)
      }
    }
  }
  for (const row of alerts.values()) {
    if (conflicts.has(row.key)) {
      row.conflict = true
      row.score = row.coordinate = row.flagged = row.value = undefined
    }
    if (row.fields.length > 1) row.value = undefined
    if (!row.line && row.fields.length === 1) {
      row.value ??= locate(records, row.file, row.id).row?.values[row.fields[0]]
    }
    if (row.priority) {
      row.review = true
      if (!row.types.length) row.types.push('未提供原因')
    } else if (row.missingFields?.length) row.types.push('仅缺失')
    else if (row.flagged && !row.types.length) row.types.push('算法标记')
  }
  return { rows: [...alerts.values()], groups, records, conflicts: conflicts.size }
}

export function explanation(row: AlertRow, run?: DetectorRun): Finding {
  return {
    kind: '疑似异常', id: '', severity: '未标注', title: '',
    locations: [{ ids: [row.id], fields: row.fields, file: row.file, lines: [],
      basis: unique([run?.method ?? '', row.score == null ? '' : '异常分数 ' + row.score,
        run?.threshold == null ? '' : '参考阈值 ' + run.threshold,
        row.flagged === true ? '检测结果已标记此行。' : row.flagged === false ? '检测结果未标记此行。' : '未提供异常判定。']),
      suggestions: ['请核查原始记录和业务范围。保留原值，确认后再决定是否修正。'] }],
  }
}

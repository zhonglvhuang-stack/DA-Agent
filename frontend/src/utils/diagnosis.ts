import type { Diagnosis, Finding, SourceRecord } from '../types/diagnosis'

// An identifier is scoped to the source file. Never fall back to the position
// in the preview or guess a source when two files contain the same identifier.
export function indexRecords(data: Diagnosis) {
  const byId = new Map<string, SourceRecord[]>()
  const files = new Set(data.issues.flatMap(issue => issue.locations.map(item => item.file)).filter(Boolean))
  for (const row of data.records) {
    if (row.file) files.add(row.file)
    const group = byId.get(row.id)
    if (group) group.push(row)
    else byId.set(row.id, [row])
  }
  return { byId, multipleSources: files.size > 1 }
}

export function locate(index: ReturnType<typeof indexRecords>, file: string, id: string) {
  const rows = index.byId.get(id) ?? []
  const matches = file ? rows.filter(row => row.file === file) : rows
  // A single-file preview may omit the file name. Match only an unambiguous ID.
  const candidates = !matches.length && !index.multipleSources && rows.length === 1 && !rows[0].file ? rows : matches
  if (candidates.length === 1) return { row: candidates[0] }
  return { reason: candidates.length > 1 ? '标识不唯一，需核对来源' : '未返回对应记录' }
}

export function unique(values: string[]) {
  return [...new Set(values.filter(Boolean))]
}

export function issueTitle(issue: Finding, sample?: boolean) {
  if (sample) return '第 ' + issue.locations[0].ids[0] + ' 行 · ' + issue.kind
  return [issue.kind, issue.title || issue.locations[0].fields.join('、')].filter(Boolean).join(' · ')
}

export function overview(data: Diagnosis) {
  const locations = data.issues.flatMap(issue => issue.locations)
  const byLine = locations.some(item => item.lines.length) && locations.every(item => !item.ids.length)
  return [
    ['诊断问题', data.issues.length],
    ['高优先级问题', data.issues.some(issue => issue.severity !== '未标注')
      ? data.issues.filter(issue => ['高', '严重'].includes(issue.severity)).length : '—'],
    ['涉及字段', unique(locations.flatMap(item => item.fields)).length],
    [byLine ? '示例源行数' : '原行标识', new Set(locations.flatMap(item =>
      (byLine ? item.lines : item.ids).map(id => JSON.stringify([item.file, id])))).size],
  ] as const
}

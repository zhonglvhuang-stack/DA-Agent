import { object, type JsonObject } from '../api/http'
import type { Preview } from '../api/datasets'
import type { Diagnosis, Evidence, Finding, SourceRecord } from '../types/diagnosis'
import { diagnosticLabel, diagnosticEntries, publicText, taskLayers } from './taskResults'
import { unique } from './diagnosis'

function list(value: unknown): unknown[] {
  return value == null ? [] : Array.isArray(value) ? value : [value]
}

function strings(value: unknown): string[] {
  return list(value).map(publicText).filter(Boolean)
}

const kinds = new Map(Object.entries({
  numeric_outlier: '异常数值', iqr_outlier: '异常数值', type_or_format_error: '格式错误',
  missing: '缺失值', missing_value: '缺失值', missing_values: '缺失值', null: '缺失值', 缺失: '缺失值',
  duplicate: '重复记录', duplicate_row: '重复记录', duplicate_rows: '重复记录', 重复: '重复记录',
  outlier: '异常数值', anomaly: '异常数值', abnormal_value: '异常数值', 异常值: '异常数值',
  format: '格式错误', format_error: '格式错误', invalid_format: '格式错误', type_error: '格式错误',
}))
const levels = new Map(Object.entries({
  high: '高', error: '高', critical: '严重', medium: '中', moderate: '中', warning: '中', low: '低', info: '低',
}))
export function issueKind(value: unknown) {
  if (/^check joint distribution of /i.test(publicText(value))) return '字段联合分布'
  return normalized(value, kinds)
}
function normalized(value: unknown, labels: Map<string, string>) {
  const text = publicText(value)
  return labels.get(text.toLowerCase().replace(/[ -]+/g, '_')) || text || '未标注'
}
function fileOf(data: JsonObject) {
  return publicText(data.source_file ?? data.file ?? data.file_name ?? data.filename ?? data.table)
}
function rowIds(data: JsonObject) {
  return unique([data.row_id, data.row_ids, data.source_row_id, data.source_row_ids].flatMap(strings))
}

const statKeys = ['count', 'total', 'row_count', 'ratio', 'missing_count', 'missing_rate', 'duplicate_count',
  'duplicate_rate', 'affected_count', 'invalid_count', 'expected_type', 'actual_type', 'confidence',
  'threshold', 'lower_bound', 'upper_bound', 'statistic', 'valid_count', 'mean', 'median', 'min', 'max', 'std']
function statistics(data: JsonObject) {
  const summary: string[] = []
  for (const key of statKeys) {
    const text = publicText(data[key])
    if (text) summary.push(diagnosticLabel(key) + ' ' + text)
  }
  for (const value of [data.stats, data.statistics]) {
    for (const item of list(value)) {
      if (object(item)) {
        for (const [key, val] of Object.entries(item)) {
          if (publicText(val)) summary.push(diagnosticLabel(key) + ' ' + publicText(val))
        }
      } else if (publicText(item)) summary.push(publicText(item))
    }
  }
  return summary
}

function location(root: JsonObject, part: JsonObject, defaultFile: string): Evidence {
  const detail = { ...root, ...part }
  const fields = (entry: JsonObject) => strings(entry.field ?? entry.column ?? entry.column_name ?? entry.columns ?? entry.fields)
  const direct = fields(part)
  const ids = rowIds(part)
  const basis = [root, part].flatMap(item => [
    ...[item.reason, item.description, item.message, item.basis, item.rule, item.summary, item.evidence].flatMap(strings),
    ...statistics(item),
  ])
  return {
    file: fileOf(part) || fileOf(root) || defaultFile, fields: unique(direct.length ? direct : fields(root)),
    ids: ids.length ? ids : rowIds(root),
    lines: unique([detail.source_lines, detail.line, detail.line_number, detail.row, detail.row_number].flatMap(strings)),
    basis: unique([...basis, ...strings(detail.row_index).map(n => '行索引 ' + n)]),
    suggestions: unique([detail.suggestion, detail.recommendation, detail.recommended_action, detail.suggestions, detail.recommendations].flatMap(strings)),
  }
}

function finding(raw: unknown, links: JsonObject[], file: string): Finding {
  const data = object(raw) ? raw : { description: raw }
  const parts = [data.evidence, data.location, data.locations].flatMap(list).filter(object).concat(links)
    .flatMap(part => {
      const nested = [part.location, part.locations].flatMap(list).filter(object)
      return nested.length ? nested.map(loc => ({ ...part, ...loc })) : [part]
    })
  const locations = (parts.length ? parts : [{}]).map(item => location(data, item, file))
  return {
    id: publicText(data.issue_id ?? data.id),
    kind: issueKind(data.issue_type ?? data.type ?? data.kind ?? data.category ?? data.issue),
    title: publicText(data.title),
    severity: normalized(data.severity ?? data.level, levels),
    distribution: Array.isArray(data.distribution) ? data.distribution : undefined,
    locations,
  }
}

function records(layers: JsonObject[], defaultFile: string): SourceRecord[] {
  // Prefer original rows. A preview can be partial or sorted differently.
  const sources = layers.flatMap(layer => [layer, layer.diagnosis, layer.profile, layer.data_profile].filter(object))
  for (const key of ['original_rows', 'source_rows', 'preview', 'rows', 'table']) {
    for (const source of sources) {
      const table = source[key]
      const rows = object(table) ? table.rows : table
      if (!Array.isArray(rows)) continue
      const result: SourceRecord[] = []
      for (const item of rows.filter(object)) {
        const id = publicText(item.row_id ?? item.source_row_id)
        if (!id) continue
        const file = fileOf(item) || (object(table) ? fileOf(table) : '') || fileOf(source) || defaultFile
        const fields = object(item.values) ? item.values : object(item.data) ? item.data : item
        const values = Object.entries(fields).filter(([name, v]) =>
          !['row_id', 'source_row_id', 'source_file', 'file', 'file_name', 'filename'].includes(name)
          && (v == null || ['boolean', 'string', 'number'].includes(typeof v)))
        if (values.length) result.push({ id, file, values: Object.fromEntries(values.map(([k, v]) =>
          [k, v == null ? '空值' : v === '' ? '空字符串' : String(v)])) })
      }
      if (result.length) return result
    }
  }
  return []
}

// Uploaded rule groups use positive source line numbers, not row IDs or
// positions in the preview. Blank lines may have been skipped during parsing.
function uploadFinding(item: unknown, links: JsonObject[], file: string, preview?: Preview) {
  if (!preview || !object(item) || fileOf(item) !== preview.filename || links.length ||
    !['missing', 'duplicate', 'iqr_outlier'].includes(publicText(item.issue)) ||
    !Array.isArray(item.evidence) || !item.evidence.length ||
    !item.evidence.every(n => Number.isSafeInteger(n) && n > 0) || rowIds(item).length ||
    item.location != null || item.locations != null) {
    return finding(item, links, file)
  }
  const issue = finding({ ...item, evidence: undefined }, links, file)
  const part = issue.locations[0]
  part.lines = unique(item.evidence.slice(0, 10).map(String))
  part.preview = part.lines.flatMap(line => {
    const i = preview.lines.indexOf(Number(line))
    if (i < 0 || preview.lines.lastIndexOf(Number(line)) !== i) return []
    const row = preview.rowsPreview[i]
    return [{ line, values: Object.fromEntries(preview.fields.map((field, j) => [field, row[j] === '' ? '空值' : row[j]])) }]
  })
  return issue
}

export function backendDiagnosis(body: JsonObject | undefined, review: boolean, preview?: Preview) {
  const layers = body ? taskLayers(body) : []
  const sources = layers.flatMap(layer => [layer, layer.diagnosis, layer.verification].filter(object))
  const file = sources.map(fileOf).find(Boolean) ?? ''
  const read = (key: string) => diagnosticEntries(sources, key, !review)
  const items = [...read('issues'), ...read('findings')]
  const ids = items.map(item => object(item) ? publicText(item.issue_id ?? item.id) : '')
  const frequencies = new Map<string, number>()
  for (const id of ids) if (id) frequencies.set(id, (frequencies.get(id) ?? 0) + 1)
  const unmatched: unknown[] = []
  const linked = new Map<string, JsonObject[]>()
  for (const entry of read('evidence')) {
    const id = object(entry) && publicText(entry.issue_id)
    if (object(entry) && id && frequencies.get(id) === 1) {
      const group = linked.get(id) ?? []
      group.push(entry)
      linked.set(id, group)
    } else unmatched.push(entry)
  }
  const profile = layers.map(layer => layer.profile).find(object)
  const upload = !review && preview && body?.source === 'upload' &&
    (profile?.sheet_index == null || profile.sheet_index === preview.sheet) ? preview : undefined
  const issues = items.map((item, i) => uploadFinding(item, linked.get(ids[i]) ?? [], file, upload))
  const rows = review ? [] : records(layers, file)
  const data: Diagnosis = { issues, review, records: rows }
  if (upload && object(body?.explanation)) {
    data.taskRecommendation = publicText(body.explanation.recommendation)
  }
  return { data, unmatched }
}

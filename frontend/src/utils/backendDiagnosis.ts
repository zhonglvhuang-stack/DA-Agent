import { object, type JsonObject } from './json'
import type { Preview } from '../api/datasets'
import type { Diagnosis, Evidence, Finding, SourceRecord } from '../types/diagnosis'
import { diagnosticLabel, diagnosticEntries, diagnosticValue, publicText, taskLayers } from './taskResults'
import { unique } from './diagnosis'
import { reviewPlan, splitDetection } from './reviewCounts'
import { profileBands, ruleBand } from './anomalyReference'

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
const formatRules = new Map([
  ['mixed_numeric', '数值混入文本'], ['invalid_date', '日期异常'], ['whitespace', '首尾空白'],
])
export function formatRuleLabel(value: unknown) {
  return formatRules.get(publicText(value))
}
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
  'threshold', 'q1', 'q3', 'iqr', 'lower_bound', 'upper_bound', 'lower', 'upper', 'statistic', 'valid_count', 'mean', 'median', 'min', 'max', 'std']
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
  // Only diagnosticEntries can add signals. Do not fan one cell out to
  // several linked locations, or reuse a cell on a different row.
  const [part] = locations
  const signals = Array.isArray(data.signals) && locations.length === 1 && part.ids.length === 1 &&
    part.ids[0] === publicText(data.row_id) && (!fileOf(data) || part.file === fileOf(data))
    ? data.signals as Finding['signals'] : undefined
  return {
    id: publicText(data.issue_id ?? data.id),
    review: data.requires_human_review === true, actual: publicText(data.actual_value) || undefined,
    signals,
    kind: issueKind(data.issue_type ?? data.type ?? data.kind ?? data.category ?? data.issue),
    title: publicText(data.title) || formatRuleLabel(data.rule) || '',
    severity: normalized(data.severity ?? data.level, levels),
    distribution: Array.isArray(data.distribution) ? data.distribution : undefined,
    locations,
  }
}

function records(layers: JsonObject[], defaultFile: string): Pick<Diagnosis, 'records' | 'originalOrder'> {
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
      if (result.length) return {
        records: result,
        originalOrder: (key === 'original_rows' || key === 'source_rows') && result.length === rows.length,
      }
    }
  }
  return { records: [] }
}

// Uploaded rule groups use positive source line numbers, not row IDs or
// positions in the preview. Blank lines may have been skipped during parsing.
function uploadFinding(item: unknown, links: JsonObject[], file: string, preview?: Preview) {
  if (!object(item) || !fileOf(item) || (file && fileOf(item) !== file) || links.length ||
    !['missing', 'duplicate', 'iqr_outlier', 'type_or_format_error'].includes(publicText(item.issue ?? item.issue_type)) ||
    ['row_id', 'row_ids', 'source_row_id', 'source_row_ids', 'location', 'locations', 'line', 'line_number',
      'row', 'row_number', 'row_index'].some(key => item[key] != null)) {
    return finding(item, links, file)
  }
  const lines = item.source_lines ?? item.evidence
  if (!Array.isArray(lines) || !lines.length || !lines.every(n => Number.isSafeInteger(n) && n > 0)) {
    return finding(item, links, file)
  }
  // A report may include both the original evidence and normalized source_lines.
  // Keep any other evidence intact and never bind a contradictory preview.
  const positions = unique(lines.map(String))
  if (item.source_lines != null && item.evidence != null &&
    (!Array.isArray(item.evidence) || !item.evidence.every(n => typeof n === 'number') ||
      unique(item.evidence.map(String)).join(',') !== positions.join(','))) return finding(item, links, file)
  const issue = finding({ ...item, evidence: undefined }, links, file)
  const part = issue.locations[0]
  part.lines = positions
  if (preview && part.file === preview.filename) part.preview = previewRows(preview, part.lines)
  return issue
}

function previewRows(preview: Preview, lines: string[]) {
  return lines.flatMap(line => {
    const i = preview.lines.indexOf(Number(line))
    if (i < 0 || preview.lines.lastIndexOf(Number(line)) !== i) return []
    const row = preview.rowsPreview[i]
    return [{ line, values: Object.fromEntries(preview.fields.map((field, j) => [field, row[j] === '' ? '空值' : row[j]])) }]
  })
}

function isIqr(item: unknown) {
  return object(item) && publicText(item.issue ?? item.issue_type ?? item.type ?? item.kind).toLowerCase() === 'iqr_outlier'
}

export interface IqrGroup {
  file: string
  fields: string[]
  counts: number[]
  sources: string[]
  basis: string[]
  suggestions: string[]
  hasLocation: boolean
}

// A profile and a candidate often describe the same column. Counts describe
// the field, never a row ID or an additional set of algorithm predictions.
interface IqrRule { item: JsonObject, issue: Finding, candidate?: boolean }

function iqrEvidence(sources: JsonObject[], rules: IqrRule[], preview?: Preview) {
  const profiles = sources.map(s => s.profile ?? s.data_profile).filter(object)
  const files = unique(profiles.map(fileOf))
  const fallback = files.length === 1 ? files[0] : ''
  const groups = new Map<string, IqrGroup>()
  const located: Finding[] = []
  function group(file: string, fields: string[], source: string) {
    const key = JSON.stringify([file, fields])
    const value: IqrGroup = groups.get(key) ?? { file, fields, counts: [], sources: [], basis: [], suggestions: [], hasLocation: false }
    if (!value.sources.includes(source)) value.sources.push(source)
    groups.set(key, value)
    return value
  }
  function addCount(entry: IqrGroup, n: unknown) {
    if (typeof n === 'number' && Number.isSafeInteger(n) && n >= 0 && !entry.counts.includes(n)) entry.counts.push(n)
  }
  for (const profile of profiles) {
    if (!object(profile.iqr_outliers)) continue
    for (const [field, n] of Object.entries(profile.iqr_outliers)) {
      if (!publicText(field) || typeof n !== 'number' || !Number.isSafeInteger(n) || n < 0) continue
      addCount(group(fileOf(profile), [field], '数据画像'), n)
    }
  }
  for (const source of sources) {
    for (const candidate of list(source.candidate_issues).filter(object)) {
      if (['rejected', 'dismissed', 'false_positive'].includes(publicText(candidate.status))) continue
      for (const raw of list(candidate.evidence)) {
        const item = diagnosticValue(raw)
        if (!object(item) || !isIqr(item)) continue
        const issue = finding({ ...item, suggestion: diagnosticValue(candidate.suggestion) ?? item.suggestion }, [], fallback)
        if (object(raw) && typeof raw.actual_value === 'number' && Number.isFinite(raw.actual_value)) {
          issue.actual = String(raw.actual_value)
        }
        rules.push({ item, issue, candidate: true })
      }
    }
  }
  const seen = new Set<string>()
  for (const { item, issue, candidate } of rules) {
    for (const location of issue.locations) {
      const file = location.file || fallback
      const part = { ...location, file, lines: location.lines.filter(n => /^[1-9]\d*$/.test(n) && Number.isSafeInteger(Number(n))) }
      const entry = group(file, part.fields, candidate ? '候选问题' : '规则诊断')
      addCount(entry, item.count ?? item.outlier_count)
      entry.basis = unique([...entry.basis, ...part.basis.filter(text => !/^数量 \d+$/.test(text))])
      entry.suggestions = unique([...entry.suggestions, ...part.suggestions])
      if (!part.ids.length && !part.lines.length) continue
      entry.hasLocation = true
      if (!part.ids.length && !part.preview && preview && file === preview.filename) {
        part.preview = previewRows(preview, part.lines)
      }
      const key = JSON.stringify(part)
      if (seen.has(key)) continue
      seen.add(key)
      const single = issue.locations.length === 1 && (part.ids.length || part.lines.length) === 1
      const signals = part.fields.length === 1
        ? [{ kind: 'iqr', field: part.fields[0], band: ruleBand(item) }] : undefined
      located.push({ ...issue, actual: single ? issue.actual : undefined, signals, title: 'IQR 疑似离群', review: true, locations: [part] })
    }
  }
  return { groups: [...groups.values()].filter(g => g.hasLocation || g.counts.length !== 1 || g.counts[0] > 0), located }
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
  const profile = layers.map(layer => layer.profile ?? layer.data_profile).find(object)
  // Keep source positions (logical rows for JSON) after the preview is gone.
  // Only a matching live preview may supply cell values.
  const uploaded = !review && body?.source === 'upload'
  const sourceFile = (profile && fileOf(profile)) || file
  const upload = uploaded && preview && (!sourceFile || sourceFile === preview.filename) &&
    (profile?.sheet_index == null || profile.sheet_index === preview.sheet) ? preview : undefined
  const issues = items.map((item, i) => uploaded
    ? uploadFinding(item, linked.get(ids[i]) ?? [], sourceFile || preview?.filename || '', upload)
    : finding(item, linked.get(ids[i]) ?? [], file))
  const data: Diagnosis = { issues, review, ...(review ? { records: [] } : records(layers, file)) }
  if (upload) data.preview = upload
  if (!review && profile) data.references = profileBands(profile, sourceFile)
  if (uploaded && object(body?.explanation)) {
    data.taskRecommendation = publicText(body.explanation.recommendation)
  }
  const rules: IqrRule[] = []
  const other = issues.filter((issue, i) => {
    const item = items[i]
    if (review || !object(item) || !isIqr(item)) return true
    rules.push({ item, issue })
    return false
  })
  const iqr = iqrEvidence(review ? [] : sources, rules, upload)
  // Split D evidence belongs to the algorithm panel only. B's independent
  // rules and the separate missing-cell list must not become extra alerts.
  const split = !review && layers.find(splitDetection)
  if (split) {
    const plan = reviewPlan(split, profile)
    const findings = diagnosticEntries([{ issues: plan?.findings ?? [] }], 'issues', true)
    const detected = findings.map(item => finding(item, [], plan?.file || sourceFile))
    return { data, unmatched, iqr, anomalies: { ...data, issues: detected } }
  }
  return { data, unmatched, iqr, anomalies: { ...data, issues: other } }
}

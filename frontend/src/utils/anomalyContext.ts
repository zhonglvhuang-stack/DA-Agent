import type { Diagnosis, ReferenceBand } from '../types/diagnosis'
import type { DetectorRun } from '../types/charts'
import type { AlertRow } from './anomalies'
import type { analyzeRow } from './anomalyAnalysis'
import { numeric } from './anomalyReference'
import { lineLabel } from './datasetFormat'

type Entry = Pick<ReturnType<typeof analyzeRow>['entries'][number], 'field' | 'actual' | 'kind' | 'conflict'>
type Value = number | undefined
type Observation = { id: string, label: string, value?: number, current: boolean, flagged: boolean }
type Trend = { metric: '原始值' | '异常分数', source: string, points: Observation[] }
type Distribution = {
  source: string, count: number, actual: number, min: number, max: number
  median?: number, q1?: number, q3?: number
  histogram?: { bins: number[], current: number, less: number, equal: number }
}

export interface RowContext {
  field: string
  trend?: Trend
  trendNote?: string
  distribution?: Distribution
  distributionNote?: string
}

type Column = { values: Value[], source: string, sorted?: number[] }
type Order = {
  ids: string[], positions: Map<string, number>, rows: Map<string, AlertRow>
  scores?: Value[], column: (field: string) => Column | undefined
}

// Live previews are ordered prefixes. A chooses business IDs only if valid
// across the entire file. Test both mappings against *all* prefix positions.
function previewIds(preview: NonNullable<Diagnosis['preview']>, predictions?: string[]) {
  const lines = preview.lines.map(String)
  if (lines.length !== preview.rowsPreview.length || !preview.lines.every((n,i,a) =>
    Number.isSafeInteger(n) && n > 0 && (!i || n > a[i-1]))) return
  if (!predictions) return lines
  if (predictions.length !== preview.rows) return
  const key = preview.fields.indexOf('row_id')
  const matches = (ids: string[]) => ids.every((id, i) => id === predictions[i])
  if (key >= 0) {
    const ids = preview.rowsPreview.map(row => row[key])
    if (matches(ids)) return ids
  }
  if (matches(lines)) return lines
}

function orderFor(data: Diagnosis, alerts: AlertRow[], run: DetectorRun | undefined, total: number | undefined,
  row: AlertRow): Order | undefined {
  const { file, line } = row
  const scoped = alerts.filter(r => r.file === file && r.line === line)
  if (scoped.some(r => r.conflict)) return
  const rows = new Map(scoped.map(r => [r.id, r]))
  const oneFile = alerts.every(r => r.file === file) && data.records.every(r => !r.file || r.file === file)
  if (!file && !oneFile) return
  const raw = !line && data.originalOrder
    ? data.records.filter(r => r.file === file || (!r.file && oneFile)) : []
  const records = new Map(raw.map(r => [r.id, r.values]))
  if (records.size !== raw.length) return
  const preview = data.preview?.filename === file && (total == null || total === data.preview.rows) ? data.preview : undefined
  const completeRun = !line && run && (run.predictionOrder || data.sample || total === run.points.length) &&
    (total == null || total === run.points.length) && run.points.every(p =>
      (p.file === file || (!p.file && oneFile)) && rows.has(p.id))
  const points = completeRun ? run.points : undefined
  const predictions = points?.map(p => p.id)
  const prefix = preview && (line || (run?.predictionOrder && predictions))
    ? previewIds(preview, line ? undefined : predictions) : undefined
  const originalIds = raw.length && raw.length === total ? [...records.keys()] : undefined
  const ids = line ? prefix : (run?.predictionOrder || data.sample ? predictions : originalIds ?? predictions)
  if (!ids?.length || new Set(ids).size !== ids.length) return
  const positions = new Map(ids.map((id, i) => [id,i]))
  const scores = points && run?.axis === '异常分数' ? ids.map(id => rows.get(id)?.score) : undefined
  const columns = new Map<string, Column | undefined>()
  function read(field: string): Column | undefined {
    if (!field || !ids) return
    let values: Value[], source: string, complete = true
    if (points && run?.field === field && (run.axis === '观测值' || points.some(p => p.observed != null))) {
      // Sample record strings may already contain thousands separators and units.
      values = ids.map(id => numeric(run.axis === '观测值' ? rows.get(id)?.coordinate : rows.get(id)?.value))
      source = data.sample ? '样例原始记录' : '逐行观测值'
      if (run.axis === '异常分数' && values.some(n => n == null)) complete = false
    } else if (raw.length && raw.every(r => positions.has(r.id)) && raw.some(r => Object.hasOwn(r.values, field))) {
      values = ids.map(id => {
        const record = records.get(id)
        if (!record || !Object.hasOwn(record, field)) complete = false
        return numeric(record?.[field])
      })
      source = complete ? '原始记录' : '部分原始记录'
    } else if (preview && prefix) {
      const index = preview.fields.indexOf(field)
      if (index < 0) return
      values = preview.rowsPreview.map(cells => numeric(cells[index]))
      complete = prefix.length === preview.rows
      source = complete ? '上传原始记录' : '上传预览前 ' + prefix.length + ' 行'
    } else return
    const sorted = complete ? values.filter((n): n is number => n != null).sort((a,b) => a-b) : undefined
    return { source, values, sorted }
  }
  return { ids, positions, rows, scores, column(field) {
    if (!columns.has(field)) columns.set(field, read(field))
    return columns.get(field)
  } }
}

// The rightmost bin includes the maximum. Ranks count ties explicitly,
// including when the entire column has the same value.
function histogram(column: Column, actual: number): Distribution | undefined {
  const sorted = column.sorted
  if (!sorted || sorted.length < 2) return
  const min = sorted[0], max = sorted[sorted.length - 1]
  if (actual < min || actual > max || !Number.isFinite(max - min)) return
  const n = max === min ? 1 : Math.min(12, Math.ceil(Math.sqrt(sorted.length)))
  const bin = (v: number) => n === 1 ? 0 : Math.min(n - 1, Math.floor((v-min) / (max-min) * n))
  const bins = Array<number>(n).fill(0)
  let less = 0, equal = 0
  for (const value of sorted) {
    bins[bin(value)]++
    if (value < actual) less++
    if (value === actual) equal++
  }
  return { source: column.source, count: sorted.length, min, max, actual, histogram: { bins, current: bin(actual), less, equal } }
}

function profilePosition(band: ReferenceBand | undefined, actual: number): Distribution | undefined {
  if (!band?.quartiles || !band.count) return
  const { min, max } = band.quartiles
  // A rounds its numeric summary to six decimal places.
  if (actual < min - 1e-6 || actual > max + 1e-6) return
  return { ...band.quartiles, actual, count: band.count, source: '全表画像 · 分位区间' }
}

function neighbors(order: Order, index: number, values: Value[], prefix: string): Observation[] | undefined {
  if (values[index] == null) return
  const start = Math.max(0, index - 10)
  const points = values.slice(start, index + 11).map((value, i) => {
    const id = order.ids[start+i]
    const row = order.rows.get(id)
    return { id, label: prefix + id, value, current: start+i === index,
      flagged: row?.flagged === true || row?.priority === 'high' || (row?.flagged == null && !!row?.types.length) }
  })
  if (points.some(p => !p.current && p.value != null)) return points
}

// One lazy index per unfiltered analysis model. Replacing the task, detector
// or history record invalidates the whole cache, including live previews.
export function createContext(data: Diagnosis, alerts: AlertRow[], run?: DetectorRun, total?: number) {
  const scopes = new Map<string, Order | undefined>()
  return (row: AlertRow, entry: Entry): RowContext | undefined => {
    if (data.review || run?.checks === null || !row.types.length || entry.kind === 'missing' ||
      (!row.priority && row.missingFields?.length)) return
    const context: RowContext = { field: entry.field || '整行' }
    if (row.conflict || entry.conflict) return { ...context, trendNote: '当前证据有冲突，已暂停上下文对比。' }
    const key = JSON.stringify([row.file, row.line])
    if (!scopes.has(key)) scopes.set(key, orderFor(data, alerts, run, total, row))
    const order = scopes.get(key)
    const index = order?.positions.get(row.id)
    const field = entry.kind === 'cadence' ? '' : entry.field
    const column = field && index != null ? order?.column(field) : undefined
    const original = index != null ? column?.values[index] : undefined
    const actual = entry.actual ?? original
    if (original != null && original !== actual) {
      return { ...context, trendNote: '该字段的原始记录与检测值不一致，已暂停上下文对比。' }
    }
    if (order && index != null) {
      const label = (row.line ? lineLabel(row.file) : data.sample ? '样例行' : 'row_id') + ' '
      const raw = column && neighbors(order, index, column.values, label)
      if (raw) context.trend = { metric: '原始值', source: column.source, points: raw }
      else if (order.scores) {
        const points = neighbors(order, index, order.scores, label)
        if (points) context.trend = { metric: '异常分数', source: run?.predictionOrder ? '按逐行预测顺序' : '按检测结果返回顺序', points }
      }
    }
    if (!context.trend) context.trendNote = '缺少能按顺序定位的相邻观测值或逐行分数。'
    else if (context.trend.metric === '异常分数') {
      context.trendNote = field ? '相邻原值不足，趋势图展示整行异常分数。' : '分数反映整行检测结果。'
    }
    if (field && actual != null) {
      const band = data.references?.file === row.file ? data.references.fields.get(field) : undefined
      if (column?.sorted && original != null && (!band?.count || column.sorted.length === band.count)) {
        context.distribution = histogram(column, actual)
      }
      context.distribution ??= profilePosition(band, actual)
      if (!context.distribution) context.distributionNote = '缺少完整同列数据或有效的分位数画像，无法定位分布。'
      else if (entry.kind === 'rolling_mad' || entry.kind.startsWith('group_')) {
        context.distributionNote = '这里展示全列分布，检测所用的窗口或分组可能不同。'
      }
    }
    return context
  }
}

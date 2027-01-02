import { object, type JsonObject } from '../api/http'
import { publicText, taskLayers } from './taskResults'
import { backendDiagnosis, issueKind } from './backendDiagnosis'
import { countIssues, hasDetection, hasErrors } from './chartData'
import { realCompletion } from './completion'
import { reviewPlan, splitDetection } from './reviewCounts'
import type { DetectorRun, FieldRate, FillCell, FillRun, MethodScore, ProfileData, ScatterPoint, ScoreGroup } from '../types/charts'

function finite(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}
function count(value: unknown) {
  const n = finite(value)
  return n !== undefined && n >= 0 && Number.isSafeInteger(n) ? n : undefined
}
function fraction(value: unknown) {
  const n = finite(value)
  return n !== undefined && n >= 0 && n <= 1 ? n : undefined
}
function array(value: unknown): JsonObject[] {
  return Array.isArray(value) ? value.filter(object) : object(value) ? [value] : []
}
function columnName(item: JsonObject) {
  return publicText(item.field ?? item.column ?? item.column_name)
}
function methodName(item: JsonObject) {
  return publicText(item.method ?? item.algorithm ?? item.model)
}
function idOf(item: JsonObject) {
  return publicText(item.row_id ?? item.source_row_id)
}
function fileOf(item: JsonObject) {
  return publicText(item.file ?? item.source_file)
}

// A preview can contain only a handful of rows. It is never a denominator.
export function backendProfile(body: JsonObject): ProfileData {
  const layers = taskLayers(body)
  const profile = layers.flatMap(item => [item.profile, item.data_profile]).find(object) ?? layers.find(item =>
    item.columns || item.fields || item.missing_rates || item.field_stats) ?? {}
  const total = count(profile.row_count ?? profile.total_rows ?? profile.n_rows ?? profile.rows)
  const missingByName = object(profile.missing) ? profile.missing : undefined
  const columns = missingByName && Array.isArray(profile.fields) && profile.fields.every(x => typeof x === 'string')
    ? profile.fields.map(name => ({ name, missing_count: missingByName[name] }))
    : profile.columns ?? profile.fields ?? profile.field_stats ?? profile.missing_rates
  const rawFields: JsonObject[] = object(columns)
    ? Object.entries(columns).map(([name, value]) => object(value) ? { name, ...value } : { name, missing_rate: value })
    : array(columns)
  const fields: FieldRate[] = []
  for (const item of rawFields) {
    const name = publicText(item.name) || columnName(item)
    const missing = count(item.missing_count ?? item.null_count ?? item.missing)
    const rows = count(item.total ?? item.row_count) ?? total
    if (!name || rows === 0 || (rows !== undefined && missing !== undefined && missing > rows)) continue
    const rate = missing !== undefined && rows ? missing / rows : fraction(item.missing_rate ?? item.null_rate ?? item.missing_ratio)
    if (rate !== undefined) fields.push({ name, rate, missing, total: rows })
  }
  const sources = [profile, ...layers.flatMap(item => [item, item.diagnosis].filter(object))]
  const summary = sources.map(item => item.issue_counts ?? item.issue_distribution).find(v => v != null)
  const grouped = new Map<string, number>()
  const totals: JsonObject[] = object(summary) ? Object.entries(summary).map(([type, count]) => ({ type, count })) : array(summary)
  for (const item of totals) {
    const kind = issueKind(item.issue_type ?? item.type ?? item.kind ?? item.name)
    const amount = count(item.count)
    if (amount !== undefined) grouped.set(kind, (grouped.get(kind) ?? 0) + amount)
  }
  const issues = grouped.size ? Array.from(grouped, ([name, count]) => ({ name, count }))
    : countIssues(backendDiagnosis(body, false).data.issues.map(issue => issue.kind))
  return { fields, issues, total, fromList: !grouped.size }
}

function scope(item: JsonObject, parent: JsonObject) {
  return {
    method: methodName(item) || methodName(parent), unit: publicText(item.unit ?? parent.unit),
    field: columnName(item) || columnName(parent),
  }
}

function fillGroups(input: unknown) {
  const runs = new Map<string, FillRun>()
  for (const parent of array(input)) {
    for (const run of array(parent.runs ?? parent)) {
      const meta = { ...parent, ...run }
      let rows = array(run.cells ?? run.changes ?? run.rows ?? run)
      // Aligned arrays are accepted only with an explicit identifier per position.
      if (Array.isArray(run.row_ids)) {
        const { row_ids, before, after, mask } = run
        if (!Array.isArray(before) || !Array.isArray(after) || before.length !== row_ids.length ||
          after.length !== row_ids.length || (mask != null && (!Array.isArray(mask) || mask.length !== row_ids.length))) continue
        rows = row_ids.map((row_id, i) => ({ row_id, before: before[i], after: after[i], masked: Array.isArray(mask) && mask[i] }))
      }
      for (const item of rows) {
        const id = idOf(item)
        const raw = Object.hasOwn(item, 'before') ? item.before : item.original_value
        const filled = Object.hasOwn(item, 'after') ? item.after : item.imputed_value
        const before = raw === null ? null : finite(raw)
        const after = filled === null ? null : finite(filled)
        if (!id || before === undefined || after === undefined) continue
        const masked = item.masked === true || item.is_masked === true || item.masked === 1
        const info = scope(item, meta)
        const rate = fraction(item.missing_rate ?? meta.missing_rate ?? meta.mask_rate)
        const file = fileOf(item) || fileOf(meta)
        const key = JSON.stringify([info, rate, file])
        const group = runs.get(key) ?? { ...info, rate, cells: [] as FillCell[] }
        group.cells.push({ id, before: masked ? null : before, after, file, masked })
        runs.set(key, group)
      }
    }
  }
  return [...runs.values()]
}

function detectorGroups(input: unknown) {
  const runs = new Map<string, DetectorRun>()
  for (const parent of array(input)) {
    for (const item of array(parent.points ?? parent.records ?? parent.anomalies ?? parent.rows ?? parent)) {
      const id = idOf(item)
      const score = finite(item.anomaly_score ?? item.score)
      const observed = finite(item.value ?? item.observed)
      const value = score ?? observed
      if (!id || value === undefined) continue
      const axis = score == null ? '观测值' : '异常分数'
      const info = scope(item, parent)
      const file = fileOf(item) || fileOf(parent)
      const threshold = score == null ? undefined : finite(item.threshold ?? parent.threshold)
      const flag = item.is_anomaly ?? item.is_outlier ?? item.flagged
      const flagged = typeof flag === 'boolean' ? flag : flag === 1 ? true : flag === 0 ? false : undefined
      const key = JSON.stringify([info, file, axis, threshold])
      const group: DetectorRun = runs.get(key) ?? { ...info, axis, threshold, source: publicText(parent.source), points: [] as ScatterPoint[] }
      group.points.push({ id, file, value, flagged, observed: score == null ? undefined : observed })
      runs.set(key, group)
    }
  }
  return [...runs.values()]
}

export function backendExperiments(body: JsonObject) {
  const sources = taskLayers(body).flatMap(layer => [layer, layer.experiments, layer.experiment].filter(object))
  const profile = sources.map(s => s.profile ?? s.data_profile).find(object)
  function predictions(item: JsonObject) {
    if (item.status !== 'succeeded' || item.verified !== true || !Array.isArray(item.predictions) ||
      !object(item.summary) || item.summary.total_rows !== item.predictions.length) return
    const points = []
    const ids = new Set<string>()
    let alerts = 0
    for (const row of item.predictions) {
      if (!object(row) || !idOf(row) || ids.has(idOf(row)) || finite(row.score) == null ||
        (row.predicted_label !== 0 && row.predicted_label !== 1)) return
      ids.add(idOf(row))
      alerts += row.predicted_label
      points.push({ row_id: idOf(row), score: row.score, is_anomaly: row.predicted_label, value: row.value ?? row.observed, file: fileOf(row) })
    }
    if (item.summary.alert_count != null && item.summary.alert_count !== alerts) return
    return { source: item.source, method: methodName(item), field: columnName(item), threshold: item.threshold, file: fileOf(item) || (profile && fileOf(profile)), points }
  }
  function aligned(item: JsonObject) {
    if (item.source === 'D' && Array.isArray(item.predictions)) return
    const { row_ids, scores, labels } = item
    if (!Array.isArray(row_ids) || !Array.isArray(scores) || row_ids.length !== scores.length ||
      (labels != null && (!Array.isArray(labels) || labels.length !== scores.length))) return
    return { source: item.source, file: fileOf(item) || (profile && fileOf(profile)), threshold: item.threshold, method: methodName(item),
      points: row_ids.map((row_id, i) => ({ row_id, score: scores[i], is_anomaly: Array.isArray(labels) ? labels[i] : undefined })) }
  }
  const completion = realCompletion(body)
  const fills = completion?.fromReport || completion?.error ? fillGroups(completion)
    : sources.flatMap(item => [item.completion, item.imputation, item.changes]).map(fillGroups).find(items => items.length)
      ?? fillGroups(completion)
  let detectors: DetectorRun[] = []
  // A may repeat an older summary or array in the outer task envelope.
  // A split result is self-contained, never fall back to a partial list as a plot.
  const split = sources.find(splitDetection)
  for (const item of split ? [split] : sources) {
    const plan = reviewPlan(item, profile)
    if (split && !plan) {
      detectors.push({ ...scope(item, item), checks: null, axis: '异常分数', points: [] })
      break
    }
    const predicted = predictions(item)
    if (predicted && plan?.file) predicted.file = plan.file
    detectors = [predicted, item.anomaly, item.anomalies, aligned(item)].map(detectorGroups).find(items => items.length) ?? []
    if (!detectors.length && plan === null && item.verified === true && item.status === 'succeeded' &&
      Array.isArray(item.predictions)) {
      detectors.push({ ...scope(item, item), source: publicText(item.source), checks: null, axis: '异常分数', points: [] })
    }
    if (!detectors.length) continue
    if (predicted && detectors.length === 1 && predicted.points.length === detectors[0].points.length) {
      detectors[0].predictionOrder = true
    }
    if (plan !== undefined) {
      for (const run of detectors) {
        run.checks = predicted && plan && detectors.length === 1 ? plan.counts : null
        if (run.checks && plan) for (const point of run.points) {
          point.priority = plan.priorities.get(point.id)
          const fields = plan.missing?.get(point.id)
          if (fields) point.missingFields = [...fields]
        }
      }
    }
    break
  }
  return { fills, detectors }
}

function score(item: JsonObject, allowDetection: boolean): MethodScore {
  const data = object(item.metrics) ? item.metrics : item
  const error = (n: unknown) => (finite(n) ?? -1) >= 0 ? finite(n) : undefined
  return {
    method: methodName(item) || publicText(item.name) || '当前方法',
    mae: error(data.mae ?? data.MAE), rmse: error(data.rmse ?? data.RMSE),
    precision: allowDetection ? fraction(data.precision ?? data.Precision) : undefined,
    accuracy: allowDetection ? fraction(data.accuracy ?? data.Accuracy) : undefined,
    recall: allowDetection ? fraction(data.recall ?? data.Recall) : undefined,
    f1: allowDetection ? fraction(data.f1 ?? data.F1 ?? data.F1_score ?? data.f1_score) : undefined,
  }
}

// The caller passes the already filtered public task result. Group by scope,
// so a benchmark at 30% cannot be compared to a task at 10%.
export function backendScores(body: JsonObject, truth: boolean | undefined): ScoreGroup[] {
  const groups = new Map<string, ScoreGroup>()
  const layers = taskLayers(body)
  function collect(source: JsonObject, benchmark: boolean) {
    const rows = [source.comparison, source.methods, source.results, source.metrics, source.baseline].flatMap(array)
    if (!rows.length) rows.push(source)
    for (const row of rows) {
      const value = score(row, !benchmark && truth === true)
      if (!hasErrors(value) && !hasDetection(value)) continue
      if (value.method === '当前方法') {
        if (row === source.baseline) value.method = '基线'
        else if (methodName(source)) value.method = methodName(source)
      }
      const rate = fraction(row.missing_rate ?? source.missing_rate ?? row.mask_rate ?? source.mask_rate)
      const label = [publicText(row.dataset ?? source.dataset), columnName(row) || columnName(source),
        rate == null ? '' : '遮蔽率 ' + Number((rate * 100).toFixed(3)) + '%',
        publicText(row.unit ?? source.unit)].filter(Boolean).join(' · ')
      const key = JSON.stringify([label, benchmark])
      const group = groups.get(key) ?? { label, benchmark, scores: [] as MethodScore[] }
      if (!group.scores.some(item => JSON.stringify(item) === JSON.stringify(value))) group.scores.push(value)
      groups.set(key, group)
    }
  }
  for (const layer of layers) {
    if (layer.evaluation) array(layer.evaluation).forEach(item => collect(item, false))
    if (layer.metrics || layer.comparison || layer.baseline) collect(layer, false)
    array(layer.benchmark_summary).forEach(item => collect(item, true))
  }
  return [...groups.values()]
}

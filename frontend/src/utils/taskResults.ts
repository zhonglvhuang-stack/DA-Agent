import { credentialValue, object, publicText, type JsonObject } from './json'
import { reviewPlan, splitDetection } from './reviewCounts'
import type { AnomalySignal, DistributionRow } from '../types/diagnosis'
import { numeric, ruleBand } from './anomalyReference'
export { publicText }

// Only descend through task envelopes. A row's own id, status or scores do not
// describe the task, and a verifier inside an envelope cannot be ignored.
export function taskLayers(data: JsonObject) {
  const layers = [data]
  for (const layer of layers) {
    if (object(layer.report) && (layer.report.mode === 'real_completion' ||
      layer.report.mode === 'controlled_completion' || Array.isArray(layer.report.predictions))) {
      layers.push(layer.report)
    }
    for (const child of [layer.result, layer.data, layer.output]) {
      if (object(child)) layers.push(child)
    }
  }
  return layers
}

function truthFlag(data: JsonObject): boolean | undefined {
  const flags = [data.has_ground_truth, data.hasGroundTruth, data.ground_truth_available,
    data.has_labels, data.has_true_labels, data.labels_available]
  for (const labels of [data.ground_truth, data.true_labels, data.y_true, data.injected_labels]) {
    if (Array.isArray(labels)) flags.push(labels.some(value => value != null))
    else if (object(labels)) flags.push(labels.available)
    else if (typeof labels === 'boolean' || labels === null) flags.push(labels === true)
  }
  if (flags.includes(false)) return false
  if (flags.includes(true)) return true
}

// A e1c8f4b isolates the requested label before profiling. Only the verified
// D invocation can confirm that the label was actually used for evaluation.
function verifiedLabel(layer: JsonObject) {
  const { request, result, executions } = layer
  if (layer.source !== 'upload' || layer.status !== 'succeeded' || !object(request) ||
    !request.dataset_id || request.mode !== 'anomaly' || !object(request.params) ||
    !object(result) || result.status !== 'succeeded' || result.verified !== true ||
    !object(result.metrics) || !Array.isArray(executions)) return false
  if (splitDetection(result)) {
    if ((result.source != null && result.source !== 'D') ||
      !reviewPlan(result, object(layer.profile) ? layer.profile : undefined)) return false
  } else if (result.source !== 'D') return false
  const label = request.params.label_column
  const last: unknown = executions.at(-1)
  if (typeof label !== 'string' || !label.trim() || label === 'row_id' || !object(last) ||
    last.tool !== 'run_anomaly' || last.status !== 'verified' || !object(last.params) ||
    last.params.label_column !== label || !object(last.verification)) return false
  const { passed, checks, continue: more } = last.verification
  return passed === true && !more && object(checks) && checks.metric_scope === true &&
    Object.values(checks).every(v => v === true)
}

export function groundTruth(layers: JsonObject[], previous?: boolean): boolean | undefined {
  const flags = layers.flatMap(layer => [layer, layer.metadata, layer.metrics].filter(object).map(truthFlag))
  if (previous === false || flags.includes(false)) return false
  if (previous === true || flags.includes(true) || layers.some(verifiedLabel)) return true
}

// Accept key/value metrics and tabular metrics such as { metric: 'F1', value: 0.9 }.
// A detector's predicted labels and scores alone are not evaluation ground truth.
const detectionMetric = /^(?:micro|macro|weighted|binary|avg|mean|anomaly|detection)?(?:f1(?:score|分数)?|precision|recall|accuracy|auc|rocauc|prauc|averageprecision|精确率|精准率|查准率|召回率|查全率|准确率)(?:micro|macro|weighted|score)?$/i
function isMetric(name: unknown) {
  return typeof name === 'string' && detectionMetric.test(name.replace(/[\s_-]/g, ''))
}

// Plain text and Markdown are opaque server artifacts. Reject explicit
// unsupported scores instead of rewriting the signed-off report.
export function hasDetectionScore(text: string) {
  const plain = text.replace(/[*_~]/g, '')
  if (/(?:\b(?:f1(?:[- ]?score)?|precision|recall|accuracy|roc[- ]?auc|pr[- ]?auc)\b|精确率|查准率|召回率|查全率|准确率)\s*(?:[：:=|]|为)?\s*\d/i.test(plain)) return true
  const lines = plain.split(/\r?\n/)
  return lines.some((line, i) => {
    if (!line.includes('|') || !/^\s*\|?[\s:|-]+$/.test(lines[i + 1] ?? '')) return false
    const cells = line.split('|')
    for (let j = i + 2; j < lines.length && lines[j].includes('|'); j++) {
      const row = lines[j].split('|')
      if (cells.some((key, index) => isMetric(key) && /^\s*\d/.test(row[index] ?? ''))) return true
    }
    return false
  })
}

// Only the dedicated execution adapter may read step metadata. Keep raw calls,
// prompts and arguments out of every generic table and the expandable JSON.
const privateField = /api[_-]?key|token|password|secret|authorization|trace|raw[_-]?(?:request|response|output)|tool[_-]?(?:call|output)|headers|prompt|^(?:raw|arguments|inputs?|params|parameters|logs?|plan|planning|agent_plan|execution|execution_steps|execution_log|timeline|steps|events)$/i

// A review attachment is returned verbatim. Check the whole JSON document,
// including nested evidence, before making that original file available.
const reviewOutput = new Set(['raw', 'processed_data', 'processed_file', 'completed_data', 'completion',
  'imputation', 'anomaly', 'anomalies', 'output_ref', 'evaluation', 'metrics', 'scores',
  'prediction', 'predictions', 'imputed_cells', 'imputed_mask', 'review_rows', 'labels', 'result',
  'review_candidates', 'missing_values'])
function reviewParams(mode: unknown, params: JsonObject) {
  if (mode === 'diagnose') return !Object.keys(params).length
  if (mode !== 'completion' && mode !== 'anomaly') return false
  const field = (v: unknown) => typeof v === 'string' && !!publicText(v)
  return Object.entries(params).every(([key, v]) => {
    if (key === 'numeric_columns') return Array.isArray(v) && v.every(field)
    if (mode === 'anomaly') return key === 'label_column' && field(v)
    return ['rank', 'n_iter_max', 'seed', 'missing_rate'].includes(key) && typeof v === 'number' && Number.isFinite(v)
  })
}
export function containsReviewOutput(report: JsonObject): boolean {
  function inspect(value: unknown): boolean {
    if (Array.isArray(value)) return value.some(inspect)
    return object(value) && Object.entries(value).some(([key, child]) => {
      if (child == null) return false
      // A echoes the submitted input options even when the tool output is withheld.
      if (value === report.request && key === 'params' && object(child)) return !reviewParams(value.mode, child)
      return privateField.test(key) || reviewOutput.has(key) || inspect(child)
    })
  }
  return inspect(report)
}

// A's mask includes both native gaps and artificially hidden cells. Never use
// its size as the denominator for MAE/RMSE, or publish the raw mask as evidence.
function mappedPredictions(data: JsonObject) {
  const { row_ids: ids, feature_names: names, prediction, imputed_mask: mask } = data
  if (!Array.isArray(ids) || !Array.isArray(names) || !Array.isArray(prediction) || !Array.isArray(mask)
    || !names.length || !ids.length || ids.length !== prediction.length || ids.length !== mask.length
    || !names.every(publicText) || !ids.every(publicText) || new Set(names.map(publicText)).size !== names.length
    || new Set(ids.map(publicText)).size !== ids.length) return
  const rows = []
  for (let i = 0; i < ids.length; i++) {
    const values = prediction[i], flags = mask[i]
    if (!Array.isArray(values) || !Array.isArray(flags) || values.length !== names.length || flags.length !== names.length) return
    for (let j = 0; j < names.length; j++) {
      if (typeof flags[j] !== 'boolean' || !Number.isFinite(values[j])) return
      if (flags[j]) rows.push({ 行标识: ids[i], 字段: names[j], 预测值: values[j] })
    }
  }
  if (rows.length === data.imputed_cell_count && rows.length) return rows
}

// Filter the stored copy as well as the tables so the expandable field view
// cannot expose a value that has been withheld from evaluation.
export function publicResult(data: JsonObject, truth: boolean | undefined) {
  let hiddenMetrics = false
  const layers = taskLayers(data)
  const hideErrors = layers.some(layer => layer.mode === 'real_completion' ||
    (layer.mode === 'controlled_completion' && layer.source === 'C' &&
      (!object(layer.metrics) || typeof layer.metrics.n_evaluated !== 'number'
        || !Number.isSafeInteger(layer.metrics.n_evaluated) || layer.metrics.n_evaluated <= 0)))
  function filter(value: unknown, inherited: boolean | undefined): unknown {
    if (Array.isArray(value)) return value.map(item => filter(item, inherited)).filter(item => item !== undefined)
    if (typeof value === 'string' && credentialValue.test(value)) return undefined
    if (!inherited && typeof value === 'string' && hasDetectionScore(value)) {
      hiddenMetrics = true
      return undefined
    }
    if (!object(value)) return value
    const supported = inherited === false ? false : truthFlag(value) ?? inherited
    if (!supported && (isMetric(value.metric) || isMetric(value.metric_name)
      || ('value' in value && isMetric(value.name)))) {
      hiddenMetrics = true
      return undefined
    }
    const entries: [string, unknown][] = []
    if (value.source === 'C' && value.status === 'succeeded' && value.mode === 'controlled_completion') {
      const rows = mappedPredictions(value)
      if (rows) entries.push(['predictionRows', rows])
    }
    for (const [key, item] of Object.entries(value)) {
      if (key === 'predictionRows') continue
      // Legacy algorithm metric arrays remain available. Agent batches are read separately.
      if (key === 'benchmark_summary' && object(item) && ('cases' in item || 'batches' in item)) continue
      if (hideErrors && /^(?:mae|rmse)$/i.test(key)) continue
      if (['completed_values', 'imputed_mask', 'evaluation_mask', 'ground_truth', 'true_labels', 'y_true'].includes(key)) continue
      if (privateField.test(key) || /^(?:reference[_-]?(?:answer|solution|output)|gold[_-]?answer|evaluator)$/i.test(key)
        || ['request', 'rounds', 'executions', 'planner_source', 'model_id'].includes(key)) continue
      if (!supported && (isMetric(key) || /^(tp|fp|tn|fn|confusion_matrix)$/i.test(key))) {
        hiddenMetrics = true
        continue
      }
      const filtered = filter(item, supported)
      if (filtered !== undefined) entries.push([key, filtered])
    }
    return Object.fromEntries(entries)
  }
  const body = filter(data, truth)
  return { body: object(body) ? body : {}, hiddenMetrics }
}

// Review is a diagnostic view, never a dump of the unverified tool response.
const diagnosticFields: Record<string, string> = {
  issue: '问题类型', recommended_action: '治理建议', q1: '第一四分位数', q3: '第三四分位数',
  iqr: '四分位距', lower: '下界', upper: '上界', outlier_count: '离群数量', duplicate_groups: '重复组数',
  issue_id: '问题编号', issue_type: '问题类型', type: '类型', kind: '类型', title: '标题', description: '描述',
  id: '编号', category: '类别', level: '等级', source_row_ids: '原行标识', locations: '位置',
  basis: '判定依据', threshold: '阈值', lower_bound: '下界', upper_bound: '上界', summary: '摘要',
  valid_count: '有效数', mean: '均值', median: '中位数', min: '最小值', max: '最大值', std: '标准差',
  suggestions: '建议', recommendations: '建议', row_count: '记录数', invalid_count: '格式错误数',
  reason: '原因', message: '说明', severity: '严重程度', confidence: '置信度',
  file: '文件', filename: '文件名', file_name: '文件名', source_file: '源文件', table: '表名',
  column: '列名', columns: '列名', field: '字段', fields: '字段', column_name: '列名',
  row: '行号', row_id: '原行标识', row_ids: '原行标识', row_index: '行索引', row_number: '行号',
  line: '行号', line_number: '行号', sample_id: '样本编号', source_row_id: '原行标识',
  location: '位置', evidence: '证据', statistics: '统计依据', stats: '统计依据', statistic: '统计量',
  source_lines: '源文件行号',
  count: '数量', total: '总数', ratio: '占比', missing_count: '缺失数', missing_rate: '缺失率',
  duplicate_count: '重复数', duplicate_rate: '重复率', affected_count: '影响范围',
  expected_type: '预期类型', actual_type: '实际类型', rule: '规则', suggestion: '建议',
  recommendation: '建议', requires_human_review: '需人工复核',
}
export function diagnosticLabel(key: string) {
  return Object.hasOwn(diagnosticFields, key) ? diagnosticFields[key] : key
}
export function diagnosticValue(value: unknown): unknown {
  if (typeof value === 'string' && (credentialValue.test(value) || hasDetectionScore(value))) return undefined
  if (Array.isArray(value)) return value.map(diagnosticValue)
  if (!object(value)) return value
  const entries = Object.entries(value).filter(([key]) => Object.hasOwn(diagnosticFields, key))
    .map(([key, item]) => [key, diagnosticValue(item)] as const).filter(([, item]) => item != null)
  return entries.length ? Object.fromEntries(entries) : undefined
}

export function distributionFields(value: unknown) {
  return Array.isArray(value) ? value.map(publicText) : []
}

// Only use combinations returned by the backend. A sample line is a source
// file position, not a row_id, and a missing count is not a zero.
export function distributionRows(value: unknown): DistributionRow[] {
  if (!Array.isArray(value)) return []
  return value.filter(object).flatMap(row => {
    if (!Array.isArray(row.values) || !row.values.length) return []
    const values = row.values.map((v: unknown) => {
      if (v === '') return '空字符串'
      if (v === null) return '空值'
      const text = typeof v === 'boolean' ? String(v) : publicText(v)
      return text && !hasDetectionScore(text) ? text : '—'
    })
    const count = typeof row.count === 'number' && Number.isSafeInteger(row.count) && row.count >= 0
      ? row.count : undefined
    const lines = Array.isArray(row.sample_lines) ? row.sample_lines.filter(n => Number.isSafeInteger(n) && n > 0) : []
    return [{ values, count, lines }]
  })
}

const detectionMethods = new Map([
  ['iqr', 'IQR（四分位距）'],
  ['mad', 'MAD（中位数绝对偏差）'],
])

const reasonLabels = new Map([
  ['missing', '缺失问题'], ['iqr', 'IQR 离群'], ['tail', '尾部分布异常'], ['density', '密度异常'],
  ['lof', 'LOF 局部离群'], ['rolling_mad', '滚动 MAD 离群'], ['cadence', '时间间隔异常'],
  ['regression_residual', '回归残差异常'], ['fusion', '多方法融合'], ['mad', 'MAD 离群'],
  ['formula_violation', '公式不一致'], ['aggregate_sum', '合计不一致'], ['non_positive', '非正值'],
  ['group_iqr', '组内 IQR 离群'], ['group_mad', '组内 MAD 离群'], ['isolation', '孤立异常'],
  ['iforest', '孤立森林'], ['rare', '低频取值'],
])

function evidenceText(value: unknown) {
  const text = publicText(value)
  return text && !hasDetectionScore(text) ? text : ''
}

function signal(item: JsonObject, additional = false): AnomalySignal {
  const kind = evidenceText(item.anomaly_type ?? item.method).toLowerCase()
  return {
    kind, field: evidenceText(item.column ?? item.field), additional,
    actual: numeric(item.actual_value), expected: numeric(item.expected_value),
    difference: numeric(item.difference), formula: evidenceText(item.formula) || undefined,
    band: kind === 'iqr' ? ruleBand(item) : undefined,
  }
}

// D can attach several methods to a single alert. Keep corroborating methods
// on that alert, without exposing raw payloads or counting extra predictions.
function methodEvidence(item: JsonObject) {
  const primary = detectionMethods.get(publicText(item.method ?? item.anomaly_type).toLowerCase())
  const basis = primary ? ['主要依据 · ' + primary] : []
  const signals = [signal(item)]
  if (!Array.isArray(item.additional_evidence)) return { basis, signals }
  const file = publicText(item.source_file ?? item.file ?? item.filename ?? item.file_name)
  const extra = new Set<string>()
  for (const part of item.additional_evidence.filter(object)) {
    if ([part.row_id, part.source_row_id].some(id => id != null && publicText(id) !== publicText(item.row_id))) continue
    if ([part.source_file, part.file, part.filename, part.file_name].some(name => name != null && publicText(name) !== file)) continue
    const detail = signal(part, true)
    const { field, kind } = detail
    const reason = reasonLabels.get(kind)
    if (!reason || (!field && (part.column != null || part.field != null))) continue
    signals.push(detail)
    if (field && field !== signals[0].field) {
      const value = evidenceText(part.actual_value)
      extra.add('补充依据 · ' + field + ' · ' + reason + (value ? ' · 实际值 ' + value : ''))
      continue
    }
    const method = detectionMethods.get(publicText(part.method ?? part.anomaly_type).toLowerCase())
    if (method && method !== primary) extra.add('补充依据 · ' + method)
    else if (!method && reason && part.anomaly_type !== item.anomaly_type) extra.add('补充依据 · ' + reason)
  }
  return { basis: [...basis, ...extra], signals }
}

function diagnosticEntry(item: unknown, includeCells: boolean) {
  const entry = diagnosticValue(item)
  if (object(item) && object(entry) && item.row_id != null && publicText(item.anomaly_type)) {
    entry.issue_type = 'numeric_outlier'
    const type = evidenceText(item.anomaly_type)
    entry.title = reasonLabels.get(type.toLowerCase()) ?? (detectionMethods.has(type.toLowerCase()) ? type.toUpperCase() : type)
    entry.severity = item.priority === 'high' ? 'high' : '待核查'
    if (includeCells) {
      entry.requires_human_review = true
      entry.actual_value = evidenceText(item.actual_value)
      const evidence = methodEvidence(item)
      entry.signals = evidence.signals
      const values = [['异常分数', item.score], ['实际值', item.actual_value], ['预期值', item.expected_value],
        ['差值', item.difference], ['公式', item.formula]].flatMap(([name, v]) =>
        publicText(v) && !hasDetectionScore(publicText(v)) ? [name + ' ' + publicText(v)] : [])
      entry.basis = [...evidence.basis, ...values]
    }
  }
  if (!object(item) || !object(entry) || !Array.isArray(item.cells)) return entry
  const rows = distributionRows(item.cells)
  if (!rows.length) return entry
  // Joint-distribution responses repeat serialized cells and full CSV lines
  // inside these two strings. Keep compact descriptions and structured data.
  for (const key of ['description', 'evidence']) {
    const text = entry[key]
    if (typeof text === 'string' && (text.length > 300 || /[\r\n]|sample_lines/.test(text))) delete entry[key]
  }
  entry.basis ??= '联合分布 · 已返回 ' + rows.length + ' 个组合'
  if (includeCells) entry.distribution = rows
  return entry
}

// Results may repeat the whole issues array at the top and under result.
// Keep multiplicity inside one source, including two identical-looking issues.
export function diagnosticEntries(sources: JsonObject[], key: string, includeCells = false) {
  const seen = new Set<string>()
  return sources.flatMap(source => {
    const value = source[key]
    const rows = (Array.isArray(value) ? value : [value])
      .map(item => diagnosticEntry(item, includeCells)).filter(item => item != null)
    if (!rows.length) return []
    const signature = JSON.stringify(rows)
    if (seen.has(signature)) return []
    seen.add(signature)
    return rows
  })
}

export function diagnosticResult(layers: JsonObject[], review: boolean) {
  const body: JsonObject = {}
  const sources = review ? layers.flatMap(layer => [layer, layer.diagnosis, layer.verification].filter(object)) : layers
  for (const layer of sources) {
    for (const key of ['reason', 'error', 'message', 'description', 'note', 'summary', 'diagnosis']) {
      if (typeof layer[key] === 'string' && (review || key === 'reason' || key === 'error')) {
        const text = diagnosticValue(layer[key])
        if (text) body[key] ??= text
      }
    }
    if (!review) continue
    for (const key of ['source_file', 'file', 'filename', 'file_name']) {
      if (publicText(layer[key])) body[key] ??= publicText(layer[key])
    }
    for (const key of ['recommendations', 'suggestions', 'warnings']) {
      const value = diagnosticValue(layer[key])
      if (value == null) continue
      body[key] ??= value
    }
  }
  if (review) for (const key of ['issues', 'findings', 'evidence']) {
    const items = diagnosticEntries(sources, key)
    if (items.length) body[key] = items
  }
  return body
}

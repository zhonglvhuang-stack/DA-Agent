import { hintLevels, type BenchmarkBatch, type BenchmarkCase, type Dimension, type Judgement,
  type Pair, type Verdict, type Version } from '../types/benchmark'
import { baselineSummary } from './baseline'
import { object, type JsonObject as Dict } from './json'

export const versions = { baseline: '基线', improved: '改进版' }
export const verdicts = { success: '成功', partially: '部分成功', failed: '失败', skipped: '跳过', pending: '待提供' }
export const outcomes = Object.keys(verdicts) as Verdict[]
export const dimensions: { key: Dimension, name: string, weight: number }[] = [
  { key: 'm1', name: '上下文证据准确性', weight: 0.8 },
  { key: 'm2', name: '问题分析详细程度', weight: 0.15 },
  { key: 'm3', name: '推理相关性', weight: 0.05 },
]
export const sources = { live: '真实运行', replay: '缓存回放', mock: '模拟响应', unknown: '来源待提供' }
export const display = (n?: number) => n == null ? '—' : String(n)
export const change = (n: number) => (n > 0 ? '+' : '') + display(n)
export const threshold = (n: number) => n < 0.45 ? 'failed' : n < 0.85 ? 'partially' : 'success'

const number = (v: unknown) => typeof v === 'number' && v >= 0 && v <= 1 ? v : undefined
// Never serialize input objects to the UI. Only approved scalars survive this adapter.
function clean(v: unknown): string {
  if (typeof v === 'number' && Number.isFinite(v)) return String(v)
  if (typeof v !== 'string' || /sk-[\w-]{8,}|bearer\s+\S+|(?:password|secret|token|authorization|api.?key|prompt|reference.?answer|参考答案|原始提示词)\s*["']?\s*[:=：]|\b(?:precision|recall|f1)\b/i.test(v)) return ''
  return v.trim()
}
function values(v: unknown) {
  return (Array.isArray(v) ? v : [v]).map(clean).filter(Boolean)
}
function evidence(v: unknown): string {
  if (Array.isArray(v)) return v.map(evidence).filter(Boolean).join('\n')
  if (!object(v)) return clean(v)
  return ['file', 'field', 'column', 'row_id', 'row_ids', 'source_lines', 'basis', 'text'].flatMap(k => {
    const text = values(v[k]).join('、')
    return text ? [k + ' · ' + text] : []
  }).join('  ')
}
function canonical(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(canonical)
  if (object(v)) return Object.fromEntries(Object.keys(v).sort().map(key => [key, canonical(v[key])]))
  return v
}
function configuration(v: unknown, index: Map<string, number>) {
  const data = object(v) ? v : { config_id: v }
  const fields = ['config_id', 'id', 'evaluator', 'model', 'revision', 'rubric_version', 'temperature', 'seed']
  const parts = fields.flatMap(k => clean(data[k]) ? [k + ' ' + clean(data[k])] : [])
  if (!parts.length) return { id: undefined, label: '' }
  // Compare the full configuration independent of key order. Keep the raw key local to parsing.
  const key = JSON.stringify(canonical(data))
  if (!index.has(key)) index.set(key, index.size + 1)
  const id = index.get(key)!
  return { id, label: '配置 ' + id + ' · ' + parts.join(' · ') }
}

function judgement(row: Dict): Judgement {
  const warnings: string[] = []
  const scores = object(row.scores) ? row.scores : row
  const dims: Judgement['dimensions'] = {}
  for (const { key } of dimensions) {
    dims[key] = number(scores[key])
    if (scores[key] != null && dims[key] == null) warnings.push(key + ' 取值无效')
  }
  const raw = 'final_score' in row ? row.final_score : row.score
  const score = number(raw)
  if (raw != null && score == null) warnings.push('得分无效')
  const status = 'final_status' in row ? row.final_status : row.status ?? row.result
  const verdict = typeof status === 'string' && Object.hasOwn(verdicts, status) ? status as Verdict : 'pending'
  if (status != null && status !== verdict) warnings.push('判定无法识别')
  if (score != null) {
    if (verdict !== 'pending' && verdict !== threshold(score)) warnings.push('判定与分数区间不一致')
    if (dimensions.every(d => dims[d.key] != null)) {
      const weighted = dimensions.reduce((sum, d) => sum + dims[d.key]! * d.weight, 0)
      if (Math.abs(score - weighted) > 1e-6) warnings.push('加权分与提供分数不一致')
    }
  }
  return { id: clean(row.review_id), score, dimensions: dims, verdict, warnings,
    reason: clean(row.failure_reason ?? row.skip_reason ?? row.reason) }
}

export function parseBatch(raw: unknown): BenchmarkBatch {
  if (object(raw) && 'by_case' in raw) {
    const baseline = baselineSummary(raw, clean)
    const cases = baseline.rows.flatMap(row => hintLevels.map(level => ({
      case_id: row.id, prompt_level: level, version: 'baseline', status: row.hints[level],
    })))
    return { ...parseBatch({ batch_id: raw.stamp, evaluated_at: raw.generated_at, cases }), baseline }
  }
  if (!object(raw) || !Array.isArray(raw.cases)) throw new Error('需要包含 cases 数组的评测批次。')
  const configs = new Map<string, number>()
  const config = raw.config ?? raw.config_id
  const defaultConfig = configuration(config, configs)
  const cases: BenchmarkCase[] = []
  const groups = new Map<string, BenchmarkCase[]>()
  for (const row of raw.cases) {
    if (!object(row) || !clean(row.case_id) || (row.version !== 'baseline' && row.version !== 'improved')) continue
    const id = clean(row.case_id)
    const level = clean(row.prompt_level ?? row.level)
    const cfg = configuration('config' in row ? row.config : 'config_id' in row ? row.config_id : config, configs)
    const key = JSON.stringify([id, level, cfg.id])
    const final = judgement(row)
    const reviews: Judgement[] = []
    const seen = new Map<string, Judgement>()
    if (row.reviews != null && !Array.isArray(row.reviews)) final.warnings.push('评审格式无效')
    for (const item of Array.isArray(row.reviews) ? row.reviews : []) {
      if (!object(item)) { final.warnings.push('存在无效评审'); continue }
      const review = judgement(item)
      const previous = seen.get(review.id)
      if (review.id && previous) {
        if (JSON.stringify(previous) === JSON.stringify(review)) {
          final.warnings.push('已合并重复评审 ' + review.id)
          continue
        }
        final.warnings.push('同编号评审存在冲突 ' + review.id)
      }
      if (review.id) seen.set(review.id, review)
      reviews.push(review)
    }
    const source = row.run_source ?? row.source
    const entry: BenchmarkCase = {
      ...final, id, version: row.version, level, config: cfg.label, key, reviews,
      task: clean(row.task_id), rows: values(row.row_id ?? row.row_ids),
      source: source === 'live' || source === 'mock' || source === 'replay' ? source : 'unknown',
      runtime: clean(row.run_status), verification: clean(row.verification_status),
      issue: clean(row.issue), evidence: evidence(row.evidence), description: clean(row.description),
      duplicate: false, unpaired: !level ? '缺少提示等级' : !cfg.id ? '缺少评测配置' : '',
    }
    cases.push(entry)
    const group = groups.get(key) ?? []
    group.push(entry)
    groups.set(key, group)
  }
  for (const group of groups.values()) {
    const baseline = group.filter(c => c.version === 'baseline')
    const improved = group.filter(c => c.version === 'improved')
    for (const item of group) {
      item.duplicate = (item.version === 'baseline' ? baseline : improved).length > 1
      item.unpaired ||= baseline.length > 1 || improved.length > 1 ? '重复案例，待核对'
        : !baseline.length || !improved.length ? '缺少同等级、同配置的另一版本'
        : baseline[0].source !== improved[0].source ? '运行来源不同'
        : group.some(c => c.verdict === 'skipped') ? '包含跳过记录'
        : group.some(c => c.score == null || c.verdict === 'pending') ? '缺少最终分数或判定' : ''
    }
  }
  return { id: clean(raw.batch_id), time: clean(raw.evaluated_at), config: defaultConfig.label,
    cases, rejected: raw.cases.length - cases.length }
}

export function compare(batch: BenchmarkBatch) {
  const baseline = new Map(batch.cases.filter(c => c.version === 'baseline' && !c.unpaired).map(c => [c.key, c]))
  const pairs: Pair[] = []
  for (const improved of batch.cases) {
    const original = baseline.get(improved.key)
    if (improved.version === 'improved' && original && !improved.unpaired) {
      pairs.push({ baseline: original, improved, delta: Number((improved.score! - original.score!).toFixed(12)) })
    }
  }
  const means = dimensions.map(({ key }) => {
    const valid = pairs.filter(p => p.baseline.dimensions[key] != null && p.improved.dimensions[key] != null)
    const mean = (v: Version) => valid.length
      ? Number((valid.reduce((sum, p) => sum + p[v].dimensions[key]!, 0) / valid.length).toFixed(6)) : undefined
    return { key, count: valid.length, baseline: mean('baseline'), improved: mean('improved') }
  })
  return { pairs, means, unpaired: batch.cases.filter(c => c.unpaired) }
}

export function summarize(batch: BenchmarkBatch, version: Version) {
  const rows = batch.cases.filter(c => c.version === version)
  const unique = rows.filter(c => !c.duplicate)
  const counts: Record<Verdict, number> = { success: 0, partially: 0, failed: 0, skipped: 0, pending: 0 }
  let evaluated = 0
  for (const c of unique) {
    counts[c.verdict]++
    if (c.verdict !== 'skipped' && (c.verdict !== 'pending' || c.score != null
      || c.reviews.some(r => r.score != null || !['pending', 'skipped'].includes(r.verdict)))) evaluated++
  }
  return { counts, evaluated, total: unique.length, excluded: rows.length - unique.length,
    live: unique.filter(c => c.source === 'live').length }
}

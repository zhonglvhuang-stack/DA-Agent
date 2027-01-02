import type { AnomalySignal, Diagnosis, ReferenceBand } from '../types/diagnosis'
import type { AlertRow } from './anomalies'
import { numeric } from './anomalyReference'
import { unique } from './diagnosis'

const number = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 4 })
export function amount(value: number) {
  return value && (Math.abs(value) < 0.0001 || Math.abs(value) >= 1e12)
    ? value.toExponential(4) : number.format(value)
}

export function duration(minutes: number) {
  if (minutes && minutes % 1440 === 0) return amount(minutes / 1440) + ' 天'
  if (minutes && minutes % 60 === 0) return amount(minutes / 60) + ' 小时'
  return amount(minutes) + ' 分钟'
}

const distribution = '核对原表的小数点、单位和录入精度。若数值真实且业务允许，保留原值并备注原因。'
const neighbors = '对照同一业务组的相近记录，检查字段组合、量纲和分组是否合理。'
const relationship = '核对公式涉及的输入列、单位和舍入规则。预期值只供对照，不能直接覆盖原值。'
const reasons = new Map<string, [string, string, string]>([
  ['iqr', ['IQR', '该值被四分位距规则标记，需核对它与同列数据的差异。', distribution]],
  ['mad', ['MAD', '检测器根据数值偏离中位数的程度标记了这一项。', distribution]],
  ['group_iqr', ['组内 IQR', '该值被所在分组的四分位距规则标记。', neighbors]],
  ['group_mad', ['组内 MAD', '该值相对所在分组的中位数偏离较大。', neighbors]],
  ['tail', ['尾部分布', '检测器将该值标记为分布尾部的少见取值。', distribution]],
  ['rolling_mad', ['滚动 MAD', '该值相对局部时间窗口内的典型水平偏离较大。', '先核对时间排序和采样频率，再检查前后时段有无业务变化或采集缺口。']],
  ['regression_residual', ['回归残差', '检测器根据其他字段估算了预期值，实际值与估算结果存在偏差。', '核对关联字段和计量单位，并检查这种关系是否适用于当前记录。保留真实波动。']],
  ['formula_violation', ['公式校验', '检测器发现实际值与字段计算关系不一致。', relationship]],
  ['aggregate_sum', ['合计校验', '检测器发现汇总值与明细合计不一致。', '复核分组口径、重复项和漏记的明细，再核算总数。']],
  ['cadence', ['时间间隔', '相邻记录的时间间隔偏离预期周期，以下数值表示时长。', '先查节假日、停采或时区转换，再按时间顺序核对漏采和重复记录。']],
  ['lof', ['LOF', '该行与邻近样本的局部密度存在差异，无法据此确定单个错误字段。', neighbors]],
  ['density', ['密度检测', '该行的字段组合在相近样本中较少见。', neighbors]],
  ['fusion', ['多方法融合', '检测器综合多个信号标记了整行，需结合各项证据复核。', neighbors]],
  ['isolation', ['孤立检测', '该行的特征组合较容易与其他记录分离。', neighbors]],
  ['iforest', ['孤立森林', '该行的特征组合较容易与其他记录分离。', neighbors]],
  ['non_positive', ['非正值', '检测器标记了不满足正值约束的取值。', '核对该列是否允许零值、负值或占位符。']],
  ['rare', ['低频取值', '该取值在检测样本中出现较少。', '请核对分类编码、拼写和新增类别。']],
  ['missing', ['字段缺失', '检测器记录了缺失单元格。', '先核对原始表的空值和缺失标记。确认无法从来源补录后，再评估是否需要补全。']],
])

const wholeRow = new Set(['lof', 'density', 'fusion', 'isolation', 'iforest'])
const globalKinds = new Set(['iqr', 'mad', 'tail', 'sample'])

export type Comparison =
  | { type: 'range', actual: number, band: ReferenceBand, summary: string }
  | { type: 'expected' | 'interval', actual: number, expected: number, delta: number, relative?: number, summary: string }

function compare(signal: AnomalySignal, reference?: ReferenceBand): Comparison | string {
  const { actual, expected, difference, kind } = signal
  if (wholeRow.has(kind)) return '这是整行判断，未提供可归因的单字段范围。'
  if (kind === 'missing') return '缺失值无法参与数值比较。'
  if (kind === 'rolling_mad') return '未提供滚动窗口的上下界，无法绘制局部范围。'
  if (!signal.field || actual == null) return '缺少对应字段或可核对的数值，暂不绘图。'
  if (expected != null) {
    const delta = actual - expected
    const interval = kind === 'cadence'
    if (!Number.isFinite(delta) || (interval && Math.min(actual, expected) < 0) ||
        (difference != null && Math.abs(delta - difference) > 1e-8 * Math.max(1, Math.abs(delta)))) {
      return '实际值、预期值或返回差值不一致，请核对原始依据。'
    }
    const relative = expected === 0 ? undefined : delta / Math.abs(expected) * 100
    const direction = interval ? (delta > 0 ? '长' : '短') : (delta > 0 ? '高' : '低')
    const summary = !delta ? '与预期一致' : '比预期' + direction + ' ' + (interval ? duration : amount)(Math.abs(delta))
    return { type: interval ? 'interval' : 'expected', actual, expected, delta, summary,
      relative: Number.isFinite(relative) ? relative : undefined }
  }
  if (kind === 'cadence') return '未提供预期间隔，无法比较周期。'
  const band = signal.band ?? (globalKinds.has(kind) ? reference : undefined)
  if (!band || !(band.upper > band.lower)) return '缺少适用的参考范围或预期值，保留检测依据。'
  const distance = Math.max(band.lower - actual, actual - band.upper, 0)
  if (!Number.isFinite(Math.max(actual, band.upper) - Math.min(actual, band.lower))) return '数值跨度过大，暂不绘图。'
  const summary = distance ? (actual < band.lower ? '低于参考下界 ' : '高于参考上界 ') + amount(distance)
    : '落在参考范围内，仍保留原判定'
  return { type: 'range', actual, band, summary }
}

export function analyzeRow(row: AlertRow, data: Diagnosis) {
  const field = row.fields.length === 1 ? row.fields[0] : ''
  const refs = data.references
  const signals = row.issues.flatMap(issue => issue.signals ?? [])
  const missing = unique([...(row.missingFields ?? []), ...signals.filter(s => s.kind === 'missing').map(s => s.field)])
  const advice = unique(row.issues.flatMap(issue => issue.locations.flatMap(p => p.suggestions)))
  if (!signals.length && row.types.length && !missing.length) {
    signals.push({ field, kind: data.sample ? 'sample' : 'unknown' })
  }
  const seen = new Set<string>()
  const entries = signals.flatMap(signal => {
    const { kind, additional } = signal
    const name = wholeRow.has(kind) ? '' : signal.field
    const original = field && field === name && kind !== 'cadence' ? numeric(row.value) : undefined
    const actual = kind === 'missing' ? undefined : signal.actual ?? original
    const key = JSON.stringify([kind, name, actual, signal.expected, signal.formula])
    if (seen.has(key)) return []
    seen.add(key)
    const [method, reason, suggestion] = reasons.get(kind) ?? [
      row.types[0] || '检测标记', data.sample ? '样例规则标记了这条观测值。' : '详见原始依据，未提供可独立解释的检测方法。',
      '按记录标识核对原表与检测依据，确认业务含义后再决定是否修正。',
    ]
    const conflict = row.conflict || (kind !== 'missing' && kind !== 'cadence' && (missing.includes(name) ||
      (original != null && actual !== original) || signals.some(s => s.field === name &&
        s.kind !== 'cadence' && s.actual != null && actual != null && s.actual !== actual)))
    const reference = refs?.file === row.file ? refs.fields.get(name) : undefined
    const comparison = conflict ? '同一记录的证据存在冲突，请核对原始记录。'
      : compare({ ...signal, field: name, actual }, reference)
    return [{ kind, method, reason, suggestion, additional, field: name, actual, comparison, conflict, formula: signal.formula }]
  })
  const fallback = missing.length ? reasons.get('missing')![2] : '保留原值。如有业务疑问，请按行标识核对来源。'
  return { entries, missing, advice, fallback }
}

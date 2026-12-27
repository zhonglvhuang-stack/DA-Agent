import type { Detection, Experiment, Issue, Result, SampleTable } from '../types/governance'
import { display } from '../utils/numbers'

function mean(values: number[]) {
  return values.reduce((sum, value) => sum + value, 0) / values.length
}

// Linear interpolation at p * (n - 1) in ascending order.
function quantile(sorted: number[], p: number) {
  const position = p * (sorted.length - 1)
  const low = Math.floor(position)
  return sorted[low] + (sorted[Math.ceil(position)] - sorted[low]) * (position - low)
}

export function analyze(table: SampleTable, name: string): Result {
  const { rows, labeledOutliers } = table
  const missing = rows.filter(row => row.value === null)
  const values = rows.flatMap(row => row.value === null ? [] : [row.value]).sort((a, b) => a - b)
  if (values.length < 4) throw new Error('有效数值少于 4 个，无法演示四分位数检测。')

  const average = mean(values)
  const sigma = Math.sqrt(mean(values.map(value => (value - average) ** 2)))
  const q1 = quantile(values, 0.25)
  const q3 = quantile(values, 0.75)
  const lower = q1 - 1.5 * (q3 - q1)
  const upper = q3 + 1.5 * (q3 - q1)

  // Reference labels are only used for measuring error, never for fitting.
  function evaluateFill(method: string, value: number): Experiment {
    const errors = missing.map(row => value - row.reference!)
    return { method, value, mae: mean(errors.map(Math.abs)), rmse: Math.sqrt(mean(errors.map(x => x ** 2))) }
  }

  function evaluateDetection(method: string, test: (value: number) => boolean): Detection {
    const indices = rows.filter(row => row.value !== null && test(row.value)).map(row => row.index)
    const hits = indices.filter(index => labeledOutliers.includes(index)).length
    const precision = indices.length ? hits / indices.length : 0
    const recall = labeledOutliers.length ? hits / labeledOutliers.length : 0
    const f1 = precision + recall > 0 ? 2 * precision * recall / (precision + recall) : 0
    return { method, indices, precision, recall, f1 }
  }

  const zScore = evaluateDetection('3σ 法', value => Math.abs(value - average) > 3 * sigma)
  const iqr = evaluateDetection('四分位距法', value => value < lower || value > upper)
  const issues: Issue[] = []
  const first = new Map<string, number>()
  let duplicates = 0
  for (const row of rows) {
    const prior = first.get(row.key)
    if (prior !== undefined) {
      duplicates++
      issues.push({
        row: row.index, kind: '重复标识', field: table.keyLabel,
        evidence: '与第 ' + prior + ' 行的' + table.keyLabel + '相同，均为 ' + row.key + '。',
        suggestion: '核对两行对应的业务记录，再决定是否合并。示例保留两行。',
      })
    } else first.set(row.key, row.index)
    if (row.value === null) {
      issues.push({
        row: row.index, kind: '缺失值', field: table.valueLabel,
        evidence: table.valueLabel + '为空，未参与数值统计。',
        suggestion: '可在算法实验中对比均值与中位数补全的偏差。',
      })
    } else if (iqr.indices.includes(row.index)) {
      const boundary = row.value < lower ? '低于下界 ' + display(lower) : '高于上界 ' + display(upper)
      issues.push({
        row: row.index, kind: '疑似异常', field: table.valueLabel,
        evidence: '观测值 ' + display(row.value) + ' ' + table.unit + '，' + boundary + ' ' + table.unit + '。',
        suggestion: '核对原始记录及计量单位。超出四分位距范围的值仅作标记。',
      })
    }
  }
  return {
    name, table, issues, missing, duplicates, affected: new Set(issues.map(issue => issue.row)).size,
    lower, upper, detectors: [zScore, iqr],
    fills: [evaluateFill('均值补全', average), evaluateFill('中位数补全', quantile(values, 0.5))],
  }
}

import { test, expect } from '@playwright/test'
import { anomalyData } from '../src/utils/anomalies'
import { createContext } from '../src/utils/anomalyContext'
import { backendDiagnosis } from '../src/utils/backendDiagnosis'
import type { Diagnosis } from '../src/types/diagnosis'
import type { DetectorRun } from '../src/types/charts'

const file = 'sample.csv'
const ids = ['1', '01', '0', '7']
const run: DetectorRun = {
  predictionOrder: true, field: '', unit: '', method: 'D', axis: '异常分数',
  points: ids.map((id,i) => ({ id, file, value: i / 10, flagged: i === 1 })),
}
const entry = { field: 'value', kind: 'iqr', actual: 0, conflict: false }
const records = ids.map((id, i) => ({ id, file, values: { value: ['-1','0','0','1'][i] } }))
const source = { records, originalOrder: true, issues: [] }
const preview = {
  filename: file, rows: 4, fields: ['row_id', 'value'], lines: [2, 3, 5],
  rowsPreview: [['1','-1'],['01','0'],['0','14']],
}

function inspect(data: Diagnosis, runData = run, total = 4) {
  const { rows } = anomalyData(data, runData)
  return createContext(data, rows, runData, total)(rows[1], entry)
}

test('按预测标识关联乱序原值，直方图保留零值、并列值和右端点，排除其他文件', () => {
  const other = { id: '01', file: 'other.csv', values: { value: '98765' } }
  const c = inspect({ ...source, records: [other, ...[...records].reverse()] })
  expect(c?.trend?.points.map(p => [p.id, p.value])).toEqual([['1', -1], ['01', 0], ['0', 0], ['7', 1]])
  expect(c?.distribution?.histogram).toEqual({ bins: [1, 3], less: 1, equal: 2, current: 1 })
  const flat = inspect({ ...source, records: records.map(r => ({ ...r, values: { value: '0' } })) })
  expect(flat?.distribution?.histogram).toEqual({ bins: [4], current: 0, equal: 4, less: 0 })
})

test('只接受匹配整段预测的预览前缀，保留业务前导零与源行映射，局部预览不推算总体分布', () => {
  const data = { records: [], issues: [], preview }
  const partial = inspect(data)
  expect(partial?.trend?.points.map(p => p.value)).toEqual([-1,0,14])
  expect(partial?.distribution).toBeUndefined()
  const lineRun = { ...run, points: run.points.map((p,i) => ({ ...p, id: String([2,3,5,6][i]) })) }
  expect(inspect(data, lineRun)?.trend?.points.map(p => p.id)).toEqual(['2','3','5'])
  for (const mismatch of [{ filename: 'other.csv' }, { rows: 8 }, { lines: [2,2,5] },
    { rowsPreview: [['foreign', '-1'], ...preview.rowsPreview.slice(1)] }]) {
    const c = inspect({ ...data, preview: { ...preview, ...mismatch } })
    expect(c?.trend?.metric).toBe('异常分数')
    expect(c?.distribution).toBeUndefined()
  }
  const full = inspect({ ...data, preview: { ...preview, rowsPreview: [...preview.rowsPreview,['7','']], lines: [2,3,5,6] } })
  expect(full?.distribution?.count).toBe(3)
  expect(full?.trend?.points[3].value).toBeUndefined()
})

test('来源冲突、重复标识和验证失败均不拼接图表，不能把异常子集当成连续样本', () => {
  expect(inspect({ ...source, records: [...records, records[1]] })?.trend).toBeUndefined()
  expect(inspect(source, { ...run, checks: null })).toBeUndefined()
  expect(inspect(source, run, 102)?.trend).toBeUndefined()
  expect(inspect({ ...source, records: records.map(r => ({ ...r, values: { value: '5' } })) })?.trendNote).toContain('不一致')
  expect(inspect({ ...source, originalOrder: false })?.trend?.metric).toBe('异常分数')
  const { rows } = anomalyData(source, run)
  expect(createContext({ ...source, review: true }, rows, run)(rows[1], entry)).toBeUndefined()
  expect(createContext(source, rows, run)(rows[1], { ...entry, conflict: true })?.distribution).toBeUndefined()
})

test('只按源行绘制上传规则的局部趋势，JSON 行号为导出表逻辑行，离开预览不补画', () => {
  const filename = 'values.jsonl'
  const data: Diagnosis = { records: [], issues: [{
    title: 'IQR', id: '', kind: '数值异常', severity: '高',
    locations: [{ file: filename, fields: ['value'], basis: [], suggestions: [], ids: [], lines: ['3','99'] }],
  }], preview: { ...preview, filename, lines: [2,3,4] } }
  const { rows } = anomalyData(data)
  const get = createContext(data, rows, undefined, 4)
  expect(get(rows[0], entry)?.trend?.points.map(p => p.label)).toEqual(['逻辑行号 2','逻辑行号 3','逻辑行号 4'])
  expect(get(rows[1], entry)?.trend).toBeUndefined()
  expect(createContext({ ...data, preview: undefined }, rows)(rows[0], entry)?.trend).toBeUndefined()
})

test('数值画像只提供分位位置，缺失、时间间隔和整行证据不混用同列分布', () => {
  const summary = { count: 12, min: 0, q1: 1, median: 2, q3: 3, max: 4 }
  const result = { status: 'succeeded', verified: true, summary: { total_rows: 12, alert_count: 1 },
    predictions: Array.from({ length: 12 }, (_,i) => ({ row_id: i, score: i, predicted_label: Number(i === 1) })) }
  for (const stats of [summary, { ...summary, min: 4 }, { ...summary, max: NaN }, { ...summary, count: 15 }]) {
    const body = { profile: { file, rows: 12, numeric_summary: { value: stats } }, result }
    const data = backendDiagnosis(body, false).anomalies
    const detector = { ...run, points: result.predictions.map(p => ({
      id: String(p.row_id), file, value: p.score, flagged: !!p.predicted_label,
    })) }
    const { rows } = anomalyData(data, detector)
    const get = createContext(data, rows, detector, 12)
    const c = get(rows[1], entry)
    if (stats === summary) {
      expect(c?.distribution).toMatchObject({ ...summary, actual: 0 })
      expect(c?.distribution?.histogram).toBeUndefined()
    } else expect(c?.distribution).toBeUndefined()
    expect(get(rows[1], { ...entry, kind: 'cadence' })?.distribution).toBeUndefined()
    expect(get(rows[1], { ...entry, field: '' })?.distribution).toBeUndefined()
    expect(get(rows[1], { ...entry, kind: 'missing' })).toBeUndefined()
  }
})

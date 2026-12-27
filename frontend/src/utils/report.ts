import type { Result } from '../types/governance'
import { display, percent } from './numbers'

const modeLabels = { diagnose: '真实诊断', impute: '缺失补全', outlier: '异常检测' }

export function reportText(result: Result) {
  const { name, table, issues, affected, missing, duplicates, fills, detectors, input } = result
  const lines = [
    'DA-Agent · ' + name + '治理报告',
    '本地合成样例，仅供前端验证。未调用真实智能体或修改原始数据。',
    input ? '预演模式为' + modeLabels[input.mode] + '。' : '使用案例自带的示例结果。',
    ...(input?.goal ? ['用户填写的目标（仅记录）', input.goal] : []),
    '',
    '一、数据画像',
    '记录 ' + table.rows.length + ' 行，业务字段 3 个。共发现 ' + issues.length + ' 项问题，涉及 ' + affected + ' 行。',
    table.valueLabel + '缺失 ' + missing.length + ' 项，缺失率 ' + percent(missing.length / table.rows.length) + '。',
    '重复标识 ' + duplicates + ' 项，疑似异常 ' + detectors[1].indices.length + ' 项。',
    '',
    '二、问题与证据',
    ...issues.map(issue => '第 ' + issue.row + ' 行 · ' + issue.kind + ' · ' + issue.evidence),
    ...(issues.length ? [] : ['样例中未识别到问题。']),
    '',
    '三、补全实验',
    '仅用非空观测值拟合，在 ' + missing.length + ' 个预设缺失位置核对合成参考值。单位为' + table.unit + '。',
    ...fills.map(item => [item.method, '估计值 ' + display(item.value), 'MAE ' + display(item.mae), 'RMSE ' + display(item.rmse)].join('  ')),
    '',
    '四、异常检测',
    '四分位距法的参考区间为 [' + display(result.lower) + ', ' + display(result.upper) + '] ' + table.unit + '。',
    ...detectors.map(item => [item.method, '标记 ' + item.indices.length + ' 行', '精确率 ' + percent(item.precision),
      '召回率 ' + percent(item.recall), 'F1 ' + percent(item.f1)].join('  ')),
    '异常标记和重复编号需人工核实。评测仅适用于这组合成记录。',
  ]
  return lines.join('\n')
}

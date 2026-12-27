import { object, type JsonObject } from '../api/http'
import type { TaskState } from '../api/tasks'

const groups: Record<string, Record<string, string>> = {
  '/profile': {
    profile: '数据画像', data_profile: '数据画像', schema: '表结构', columns: '字段信息',
    statistics: '统计信息', preview: '数据预览', table: '数据表', samples: '数据样本', rows: '数据行',
  },
  '/diagnosis': {
    summary: '任务摘要', diagnosis: '诊断结论', issues: '问题清单', findings: '诊断发现',
    evidence: '诊断证据', recommendations: '治理建议', suggestions: '治理建议', warnings: '注意事项',
    message: '任务说明', reason: '原因', note: '说明', error: '错误说明', description: '任务描述',
  },
  '/experiments': {
    experiments: '实验结果', experiment: '实验结果', algorithms: '算法', completion: '缺失补全',
    anomaly: '异常检测', anomalies: '异常记录', imputation: '补全结果', changes: '治理变化',
  },
  '/evaluation': {
    evaluation: '实验评测', metrics: '评测指标', baseline: '基线', comparison: '对比结果', scores: '评分',
  },
  '/reports': { report: '报告摘要', report_summary: '报告摘要' },
}

export function taskSections(body: JsonObject | undefined, path: string, state: TaskState | undefined) {
  const labels = groups[path]
  const blocks: { title: string, key: string, value: unknown }[] = []
  if (!body || !labels) return blocks
  const data = [body, body.result, body.data, body.output].filter(object)
  for (const [key, title] of Object.entries(labels)) {
    const source = data.find(item => Object.hasOwn(item, key) && item[key] != null)
    if (!source) continue
    const value = source[key]
    if (state !== 'complete' && (typeof value !== 'string' || path !== '/diagnosis')) continue
    blocks.push({ title, key, value })
  }
  return blocks
}

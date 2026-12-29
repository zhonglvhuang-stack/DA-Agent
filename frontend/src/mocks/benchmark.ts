// Fictional QA inputs only. Never derive these rows from task responses or judge archives.
import type { Verdict, Version } from '../types/benchmark'
import { parseBatch } from '../utils/benchmark'

function example(n: number, version: Version, status: Verdict, score?: number, m1?: number, m2?: number, m3?: number) {
  const id = 'S-' + String(n).padStart(2, '0')
  const issue = ['库存数量为空', '仓库编码重复', '日期格式混用', '库存数量越界', '批号存在空格', '单位字段缺失', '批次待核对'][n - 1]
  return {
    case_id: id, version, issue, prompt_level: 1, run_source: 'mock', task_id: 'sample-' + id + '-' + version,
    run_status: status === 'skipped' ? 'skipped' : 'completed', verification_status: status === 'skipped' ? undefined : 'passed',
    status, score, m1, m2, m3,
    ...(status === 'skipped' ? { reason: '样例未配置评审输入' } : {
      row_id: ['R' + n + 'A', 'R' + n + 'B'], evidence: '样例库存表 · 记录 R' + n + 'A、R' + n + 'B',
      description: '在合成库存表中检查「' + issue + '」，按稳定记录标识回查两条样例记录。',
      reviews: [{ review_id: '01', score, status, m1, m2, m3 }],
      reason: status === 'failed' ? '样例证据未覆盖全部问题记录' : undefined,
    }),
  }
}

export const sampleBatch = parseBatch({
  batch_id: 'SAMPLE-01', evaluated_at: '未实际运行', config: { id: 'demo', rubric_version: '示例规则' },
  cases: [
    example(1, 'baseline', 'partially', 0.66, 0.6, 0.9, 0.9),
    example(1, 'improved', 'success', 0.9, 0.9, 0.9, 0.9),
    example(2, 'baseline', 'success', 0.9, 0.9, 0.9, 0.9),
    example(2, 'improved', 'partially', 0.66, 0.6, 0.9, 0.9),
    example(3, 'baseline', 'failed', 0.28, 0.2, 0.6, 0.6),
    example(3, 'improved', 'failed', 0.28, 0.2, 0.6, 0.6),
    example(4, 'baseline', 'partially', 0.5, 0.5, 0.5, 0.5),
    example(4, 'improved', 'partially', 0.58, 0.6, 0.5, 0.5),
    example(5, 'baseline', 'partially', 0.58, 0.6, 0.5, 0.5),
    example(5, 'improved', 'partially', 0.5, 0.5, 0.5, 0.5),
    example(6, 'improved', 'skipped'),
    example(7, 'baseline', 'pending'),
  ],
})

import { expect, test } from '@playwright/test'
import { analyze } from '../src/mocks/analyze'
import { pollTask } from '../src/api/pollTask'
import { localClient } from '../src/mocks/client'
import type { SampleTable } from '../src/types/governance'

function example(reference: number): SampleTable {
  return {
    id: 'tiny', keyLabel: '编号', groupLabel: '类别', valueLabel: '读数',
    unit: '次', labeledOutliers: [6],
    rows: [0, 1, 2, 3, null, 50].map((value, i) => ({
      index: i + 1, key: String(i === 4 ? 0 : i), group: 'A', value,
      reference: value === null ? reference : undefined,
    })),
  }
}

test('不泄漏合成参考标签，零值有效，问题数和受影响行数分开统计', () => {
  const table = example(2)
  const original = structuredClone(table)
  const result = analyze(table, '测试')
  expect(table).toEqual(original)
  expect(result.fills.map(item => item.value)).toEqual([11.2, 2])
  expect(result.fills[1].mae).toBe(0)
  expect(result.detectors[1].indices).toEqual([6])
  expect(result.issues.map(issue => issue.row)).toEqual([5, 5, 6])
  expect(result.affected).toBe(2)
  const other = analyze({ ...example(99), labeledOutliers: [1] }, '测试')
  expect(other.fills.map(item => item.value)).toEqual([11.2, 2])
  expect(other.fills[1].mae).toBe(97)
  expect(other.detectors[1].indices).toEqual([6])
  expect(other.detectors[1].f1).toBe(0)
})

test('常量列、无缺失位置和少量非空值的边界处理', () => {
  const table = example(2)
  table.rows = table.rows.map(row => ({ ...row, value: 5, reference: undefined }))
  table.labeledOutliers = []
  const result = analyze(table, '常量列')
  expect(result.detectors.map(item => item.indices)).toEqual([[], []])
  expect(result.fills.every(item => Number.isNaN(item.mae))).toBe(true)
  expect(() => analyze({ ...table, rows: table.rows.slice(0, 3) }, '太少')).toThrow('有效数值少于 4 个')
})

test('进度轮询不会重叠，任务失败后终止且返回提示', async () => {
  let active = false
  let calls = 0
  const progress: string[] = []
  const client = {
    ...localClient,
    async getProgress() {
      expect(active).toBe(false)
      active = true
      await Promise.resolve()
      active = false
      calls++
      if (calls === 1) return { status: 'running', stage: 1 } as const
      return { status: 'failed', stage: 2, message: '测试任务失败' } as const
    },
  }
  await expect(pollTask(client, 'local', AbortSignal.timeout(1500), state => progress.push(state.status), 1))
    .rejects.toThrow('测试任务失败')
  expect(progress).toEqual(['running', 'failed'])
  expect(calls).toBe(2)
})

test('取消后延迟返回的响应不会更改页面状态', async () => {
  const controller = new AbortController()
  const client = {
    ...localClient,
    async getProgress() {
      controller.abort()
      return { status: 'completed', stage: 3 } as const
    },
  }
  let updates = 0
  await expect(pollTask(client, 'local', controller.signal, () => { updates++ }, 1)).rejects.toMatchObject({ name: 'AbortError' })
  expect(updates).toBe(0)
})

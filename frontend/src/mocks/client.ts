import type { GovernanceClient } from '../api/governance'
import { stageNames } from '../types/governance'
import type { CaseSummary, Result, Stage, TaskInput } from '../types/governance'
import { reportText } from '../utils/report'
import { analyze } from './analyze'
import { readCases, readSample } from './readSamples'

type LocalTask = { id: string, input: TaskInput, start: number }
let cases: CaseSummary[] = []
let current: LocalTask | undefined
let cached: { id: string, result: Result } | undefined
let sequence = 0

function findCase(id: string) {
  const item = cases.find(entry => entry.id === id)
  if (!item) throw new Error('案例不存在，请回到工作台重新选择。')
  return item
}

function task(id: string) {
  if (current?.id !== id) throw new Error('本地预演已过期，请重新开始。')
  return current
}

const stepDuration = 900

export const localClient: GovernanceClient = {
  async listCases(signal) {
    const list = await readCases(signal)
    signal.throwIfAborted()
    cases = list
    return list
  },

  async createTask(input, signal) {
    signal.throwIfAborted()
    findCase(input.caseId)
    const id = 'local-' + (++sequence)
    current = { id, input: { ...input }, start: Date.now() }
    return { id }
  },

  async getProgress(id, signal) {
    signal.throwIfAborted()
    const elapsed = Math.max(0, Date.now() - task(id).start)
    const stage = Math.min(stageNames.length - 1, Math.floor(elapsed / stepDuration)) as Stage
    if (elapsed < 200) return { status: 'queued', stage }
    return { status: elapsed < stageNames.length * stepDuration ? 'running' : 'completed', stage }
  },

  async getResult(id, signal) {
    signal.throwIfAborted()
    const example = cases.find(item => item.exampleId === id)
    const input = example ? undefined : task(id).input
    if (cached?.id === id) return cached.result
    if (!example && (await this.getProgress(id, signal)).status !== 'completed') {
      throw new Error('预演尚未完成，请稍后重试。')
    }
    const selected = example ?? findCase(input!.caseId)
    const table = await readSample(selected.id, signal)
    signal.throwIfAborted()
    const result = analyze(table, selected.name)
    result.input = input
    cached = { id, result }
    return result
  },

  async downloadReport(id, signal) {
    const result = await this.getResult(id, signal)
    return { filename: 'DA-Agent-' + result.table.id + '-示例报告.txt', text: reportText(result) }
  },
}

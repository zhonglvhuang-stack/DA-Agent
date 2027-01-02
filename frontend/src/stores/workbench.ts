import { computed, ref, shallowRef, watch } from 'vue'
import { defineStore } from 'pinia'
import { client } from '../api/client'
import { messageOf } from '../api/governance'
import { pollTask } from '../api/pollTask'
import type { CaseSummary, Result } from '../types/governance'
import { createHistory } from '../utils/resultHistory'

export const modes = [
  { id: 'diagnose', name: '真实诊断', description: '识别数据质量问题',
    example: '检查关键字段的缺失、重复和格式错误，并标记对应记录。' },
  { id: 'impute', name: '缺失补全', description: '推算并填补缺失值',
    example: '找出缺失率较高的数值字段，比较补全前后的数据分布。' },
  { id: 'outlier', name: '异常检测', description: '定位异常数据记录',
    example: '识别明显偏离正常范围的数值，保留原始记录供人工复核。' },
] as const

export interface PreviewRecord {
  caseId: string
  dataset: string
  goal: string
  time: number
}

export const useWorkbench = defineStore('workbench', () => {
  const archive = createHistory('sample')
  const cases = ref<CaseSummary[]>([])
  const catalogError = ref('')
  const caseId = ref('')
  const currentCase = computed(() => cases.value.find(item => item.id === caseId.value))
  const dataset = computed(() => currentCase.value?.name ?? '')
  const goal = ref('')
  const example = '检查缺失和重复记录，定位偏离正常范围的数值，仅补全缺失位置，验证结果并生成报告。'
  const history = ref<PreviewRecord[]>([])
  const stage = ref<number | null>(null)

  const progress = ref<'idle' | 'queued' | 'running' | 'completed' | 'failed'>('idle')
  const busy = computed(() => progress.value === 'running' || progress.value === 'queued')
  const result = shallowRef<Result>()
  const resultId = ref('')
  const archiveId = ref('')
  const error = ref('')
  let pending: AbortController | undefined

  async function loadCases() {
    catalogError.value = ''
    try {
      cases.value = await client.listCases(AbortSignal.timeout(10000))
      setDraft()
    } catch (cause) {
      catalogError.value = messageOf(cause)
    }
  }

  function resetResult() {
    pending?.abort()
    pending = undefined
    progress.value = 'idle'
    resultId.value = ''
    archiveId.value = ''
    result.value = undefined
    error.value = ''
  }

  watch([caseId, goal], resetResult, { flush: 'sync' })

  function selectCase(id: string) {
    caseId.value = id
  }

  function setDraft(record?: PreviewRecord) {
    resetResult()
    stage.value = null
    selectCase(record?.caseId ?? cases.value[0].id)
    goal.value = record?.goal ?? ''
  }

  function start() {
    if (!currentCase.value || stage.value !== null) return
    resetResult()
    history.value.unshift({
      caseId: caseId.value, dataset: dataset.value,
      goal: goal.value.trim() || example, time: Date.now(),
    })
    history.value = history.value.slice(0, 10)
    stage.value = 0
  }

  function end() {
    if (progress.value !== 'completed') resetResult()
    stage.value = null
  }

  // Browsing a sample never creates a job. Only explicit automatic previews poll.
  async function loadResult(automatic = false) {
    const selected = currentCase.value
    if (!selected || busy.value || (!automatic && (pending || result.value || progress.value === 'failed'))) return
    resetResult()
    const controller = new AbortController()
    pending = controller
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(20000)])
    try {
      let id = selected.exampleId
      if (automatic) {
        stage.value = 0
        progress.value = 'queued'
        const input = { caseId: selected.id, goal: goal.value.trim() || example }
        id = (await client.createTask(input, signal)).id
        await pollTask(client, id, signal, step => {
          stage.value = step.stage
          progress.value = step.status === 'queued' ? 'queued' : 'running'
        })
      }
      const data = await client.getResult(id, signal)
      signal.throwIfAborted()
      if (data.table.id !== selected.id) throw new Error('返回结果与当前案例不一致。')
      result.value = data
      resultId.value = id
      if (automatic) {
        progress.value = 'completed'
        // Demo task IDs restart at each page load. Keep separate executions distinct.
        const savedAt = Date.now()
        archiveId.value = id + '-' + savedAt
        void archive.save({
          kind: 'sample', id: archiveId.value, savedAt, mode: 'sample', name: selected.name,
          target: { caseId: selected.id }, summary: data.table.rows.length + ' 行 · ' + data.issues.length + ' 项问题',
          body: { ...data, input: undefined },
        })
      }
    } catch (cause) {
      if (controller.signal.aborted) return
      error.value = messageOf(cause)
      if (automatic) progress.value = 'failed'
    } finally {
      if (pending === controller) pending = undefined
    }
  }

  return {
    cases, catalogError, caseId, currentCase, dataset, goal, example, history, archive, stage,
    progress, busy, result, resultId, archiveId, error, loadCases, selectCase, setDraft, start, end, loadResult,
  }
})

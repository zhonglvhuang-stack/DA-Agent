import { computed, ref, shallowRef, watch } from 'vue'
import { defineStore } from 'pinia'
import { apiBase, ApiError, explain, object, validId, type JsonObject } from '../api/http'
import { delay } from '../api/pollTask'
import { subscribe, type Message, type Channel } from '../api/stream'
import * as tasks from '../api/tasks'
import { completionDetails, legacySummary, presetHistory, savedTask } from '../utils/savedTask'
import { createHistory } from '../utils/resultHistory'
import { useCatalog } from './catalog'
import { useDataset } from './dataset'
import { useConnection } from './connection'

interface Job extends tasks.Target {
  id: string
  title: string
  mode?: tasks.TaskRequest['mode']
  controlled?: boolean
}
const sessionKey = 'da-task:' + apiBase
function remember(job?: Job) {
  try {
    if (!job) return sessionStorage.removeItem(sessionKey)
    const { id, caseId, datasetId, sheetIndex } = job
    sessionStorage.setItem(sessionKey, JSON.stringify({ id, caseId, datasetId, sheetIndex }))
  } catch { /* Private browsing can disable session storage. */ }
}
const sameTarget = (a: tasks.Target, b: tasks.Target) =>
  a.caseId === b.caseId && a.datasetId === b.datasetId && a.sheetIndex === b.sheetIndex

export const useTasks = defineStore('remote-tasks', () => {
  const connection = useConnection()
  const catalog = useCatalog()
  const dataset = useDataset()
  const recent = ref<Job[]>([])
  const current = shallowRef<Job>()
  const archive = createHistory(apiBase, id => {
    // Avoid re-creating a deleted local copy by auto-restoring it on reload.
    if (current.value?.id === id) remember()
  }, presetHistory(apiBase), legacySummary)
  const otherCase = ref('')
  const target = computed<tasks.Target>(() => dataset.active
    ? { caseId: '', datasetId: dataset.data?.id, sheetIndex: dataset.data?.sheet } : { caseId: catalog.caseId })
  const history = computed(() => recent.value.filter(job => sameTarget(job, target.value)))
  const progress = shallowRef<ReturnType<typeof tasks.progressOf>>()
  const result = shallowRef<JsonObject>()
  const hiddenMetrics = ref(false)
  const polling = ref(false)
  const paused = ref(false)
  const uncertain = ref(false)
  const error = ref('')
  const state = computed(() => progress.value?.state)
  const channel = ref<Channel>()
  const cards = ref<Message[]>([])
  const reportCard = computed(() => cards.value.at(-1)?.stage === 'report' ? cards.value.at(-1) : undefined)
  const downloads = computed<tasks.ReportLinks | undefined>(() => {
    const id = current.value?.id
    if (!id || !result.value || polling.value || paused.value) return
    const card = reportCard.value
    const fallback = state.value === 'complete' ? progress.value?.excelUrl : undefined
    if (channel.value === 'fallback') {
      // Polling has no report card. Keep the legacy text downloads alongside an optional workbook.
      if (fallback) return { md: tasks.reportPath(id, 'md'), json: tasks.reportPath(id, 'json'), xlsx: fallback }
      return
    }
    if (card?.status !== 'completed' && card?.status !== 'needs_review') return
    if (state.value === 'review' && card.data.kind !== 'review') return
    const paths = object(card.data.downloads) ? card.data.downloads : {}
    const md = typeof paths.md === 'string' ? paths.md : undefined
    const json = typeof paths.json === 'string' ? paths.json : undefined
    const xlsx = state.value === 'complete' && card.status === 'completed' && card.data.kind !== 'review'
      ? tasks.excelAddress(id, paths.xlsx) ?? fallback : undefined
    return md || json || xlsx ? { md, json, xlsx } : undefined
  })
  const canReport = computed(() => !!result.value && !polling.value && (state.value === 'complete' || state.value === 'review')
    && (channel.value !== 'ended' || !!downloads.value))
  const busy = computed(() => connection.sending || polling.value)
  const completion = computed(() => {
    if (!current.value || state.value !== 'complete' || !result.value || busy.value || paused.value) return
    return completionDetails(result.value, current.value.datasetId)
  })
  let pending: AbortController | undefined
  let revision = 0
  let restored = false

  function pause() {
    if (!pending) return
    pending.abort()
    pending = undefined
    paused.value = true
    polling.value = false
  }
  function clearCurrent() {
    revision++
    otherCase.value = ''
    pause()
    remember()
    current.value = undefined
    progress.value = undefined
    result.value = undefined
    cards.value = []
    channel.value = undefined
    hiddenMetrics.value = false
    paused.value = false
    if (!uncertain.value) error.value = ''
  }
  watch(target, (next, old) => {
    if ((current.value && !sameTarget(next, current.value)) || (connection.sending && !sameTarget(old, next))) clearCurrent()
  }, { flush: 'sync' })

  async function track(job: Job, trusted = false) {
    if (connection.sending || !connection.online) return
    const id = job.id.trim()
    if (!validId(id)) { error.value = '请输入有效的任务编号。'; return }
    clearCurrent()
    const controller = new AbortController()
    const signal = controller.signal
    pending = controller
    current.value = { ...job, id }
    error.value = ''
    polling.value = true
    if (trusted) remember(current.value)
    try {
      // Buffer an unknown task until its result has passed the source checks.
      const messages: Message[] = trusted ? cards.value : []
      const end = await subscribe(current.value, signal, messages, value => { channel.value = value })
      signal.throwIfAborted()
      channel.value = end ? 'ended' : 'fallback'
      if (!end) cards.value = []
      const until = Date.now() + 10 * 60_000
      let final = end && tasks.progressOf(end, id, job)
      if (final?.state === 'complete') {
        // An earlier rejected round may be superseded by a later verification.
        const check = messages.filter(m => m.stage === 'verification').at(-1)
        const report = messages.at(-1)
        if (report?.data.kind === 'review' || check?.status === 'needs_review') {
          final = { ...final, state: 'review' }
        } else if (check?.data.passed === false || check?.status === 'rejected' || check?.status === 'failed') {
          final = { ...final, state: 'failed', message: '最后一轮验证未通过，请核对任务。' }
        }
      }
      while (true) {
        const update = final && ['review', 'complete', 'failed'].includes(final.state)
          ? final : await tasks.progress(id, signal, job)
        final = undefined
        signal.throwIfAborted()
        progress.value = update.state === 'complete' ? undefined : update
        if (update.state === 'unknown') {
          error.value = '后端返回了未识别的状态，已停止自动查询。请保留编号并核对任务状态。'
          return
        }
        if (update.state !== 'queued' && update.state !== 'running') {
          if (trusted && end && update.state === 'failed') {
            cards.value = messages
            return
          }
          const response = await tasks.result(id, signal, job, update)
          signal.throwIfAborted()
          progress.value = { ...response.progress, mode: response.progress.mode ?? job.mode,
            controlled: response.progress.controlled || job.controlled === true }
          hiddenMetrics.value = response.hiddenMetrics
          result.value = response.body
          if (end) cards.value = messages
          remember(current.value)
          if (progress.value.state === 'complete') {
            const name = job.datasetId ? [dataset.preset?.title, dataset.data?.filename].filter(Boolean).join(' · ')
              : catalog.current?.name
            void archive.save(savedTask(current.value, name ?? '', response.body, progress.value))
          }
          return
        }
        if (Date.now() >= until) { paused.value = true; return }
        await delay(2000, signal)
      }
    } catch (cause) {
      if (!signal.aborted) {
        error.value = explain(cause)
        if (cause instanceof tasks.CaseMismatch && !job.datasetId && validId(cause.actual)) {
          otherCase.value = cause.actual
        }
        if (cause instanceof ApiError && !cause.status && /不一致/.test(cause.message)) {
          cards.value = []
          progress.value = undefined
          remember()
        }
      }
    } finally {
      if (pending === controller) {
        pending = undefined
        polling.value = false
      }
    }
  }

  async function submit(input: tasks.TaskRequest, title: string) {
    if (!connection.online || busy.value || uncertain.value) return
    clearCurrent()
    const submittedAt = revision
    connection.sending = true
    let id: string
    try {
      id = await tasks.submit(input, new AbortController().signal)
    } catch (cause) {
      uncertain.value = !(cause instanceof ApiError && cause.status && cause.status >= 400 && cause.status < 500)
      error.value = explain(cause)
      return
    } finally { connection.sending = false }
    const job: Job = 'case_id' in input ? { id, title, caseId: input.case_id }
      : { id, title, caseId: '', datasetId: input.dataset_id, sheetIndex: input.sheet_index }
    job.mode = input.mode
    job.controlled = input.params?.missing_rate != null
    recent.value = [job, ...recent.value.filter(item => item.id !== id)].slice(0, 10)
    if (revision === submittedAt && sameTarget(job, target.value)) await track(job, true)
  }

  function recover(id: string) {
    if (dataset.active && !dataset.data) {
      error.value = '请先完成文件预览，再查询该文件的任务。'
      return
    }
    const previous = recent.value.find(job => job.id === id.trim())
    if (previous && !sameTarget(previous, target.value)) {
      clearCurrent()
      error.value = '该任务属于其他案例，请切换到对应案例后再查询。'
      return
    }
    return track(previous ?? { id, title: '按编号查询', ...target.value }, !!previous)
  }

  function openOriginal() {
    const id = current.value?.id
    const original = otherCase.value
    if (!id || !original || busy.value || dataset.active) return
    catalog.selectCase(original)
    return recover(id)
  }

  async function restore() {
    if (restored || current.value || !connection.online) return
    restored = true
    try {
      const job: unknown = JSON.parse(sessionStorage.getItem(sessionKey) ?? 'null')
      if (!object(job) || !validId(job.id)) return
      if (validId(job.datasetId)) {
        if (job.sheetIndex != null && (typeof job.sheetIndex !== 'number' || !Number.isSafeInteger(job.sheetIndex) || job.sheetIndex < 0)) return
        dataset.active = true
        catalog.goal = ''
        await dataset.load(job.datasetId, typeof job.sheetIndex === 'number' ? job.sheetIndex : undefined)
        if (dataset.active && dataset.data?.id === job.datasetId && dataset.data.sheet === job.sheetIndex) {
          const title = '恢复上次任务 · ' + (dataset.preset?.title ?? dataset.data.filename)
          void track({ id: job.id, title, ...target.value }, true)
        }
        return
      }
      if (!validId(job.caseId)) return
      if (!catalog.cases.length) return
      catalog.selectCase(job.caseId)
      void track({ id: job.id, title: '恢复上次任务', caseId: job.caseId }, true)
    } catch { /* Ignore corrupt browser state. */ }
  }
  return {
    history, archive, current, progress, result, completion, hiddenMetrics, polling, paused, uncertain, error, state, canReport, busy,
    clearCurrent, pause, submit, recover, restore, cards, downloads, channel, reportCard, otherCase, openOriginal,
  }
})

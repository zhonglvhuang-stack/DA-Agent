import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { ApiError, explain, validId, type JsonObject } from '../api/http'
import { delay } from '../api/pollTask'
import * as tasks from '../api/tasks'
import { useConnection } from './connection'

interface Job {
  id: string
  title: string
}

export const useTasks = defineStore('remote-tasks', () => {
  const connection = useConnection()
  const history = ref<Job[]>([])
  const current = shallowRef<Job>()
  const progress = shallowRef<Awaited<ReturnType<typeof tasks.progress>>>()
  const result = shallowRef<JsonObject>()
  const polling = ref(false)
  const paused = ref(false)
  const uncertain = ref(false)
  const error = ref('')
  const state = computed(() => progress.value?.state)
  const canReport = computed(() => !!result.value && (state.value === 'complete' || state.value === 'review'))
  const busy = computed(() => connection.sending || polling.value)
  let pending: AbortController | undefined

  function pause() {
    if (!pending) return
    pending.abort()
    pending = undefined
    paused.value = true
    polling.value = false
  }

  async function track(job: Job) {
    if (busy.value || !connection.online) return
    const id = job.id.trim()
    if (!validId(id)) {
      error.value = '请输入有效的任务编号。'
      return
    }
    const controller = new AbortController()
    const signal = controller.signal
    pending = controller
    progress.value = undefined
    result.value = undefined
    current.value = { id, title: job.title }
    paused.value = false
    error.value = ''
    polling.value = true
    try {
      // Bound automatic reads. Resuming always reuses the existing task id.
      const until = Date.now() + 10 * 60_000
      while (true) {
        const update = await tasks.progress(id, signal)
        signal.throwIfAborted()
        progress.value = update
        result.value = undefined
        if (update.state === 'unknown') {
          error.value = '后端返回了未识别的状态，已停止自动查询。请保留编号并核对任务状态。'
          return
        }
        if (update.state !== 'queued' && update.state !== 'running') {
          const response = await tasks.result(id, signal)
          signal.throwIfAborted()
          if (response.state === 'failed' || (response.state === 'review' && update.state !== 'failed')) {
            progress.value = { ...update, state: response.state }
          }
          result.value = response.body
          return
        }
        if (Date.now() >= until) {
          paused.value = true
          return
        }
        await delay(2000, signal)
      }
    } catch (cause) {
      if (!signal.aborted) error.value = explain(cause)
    } finally {
      if (pending === controller) {
        pending = undefined
        polling.value = false
      }
    }
  }

  async function submit(input: tasks.TaskRequest, title: string) {
    if (!connection.online || busy.value || uncertain.value) return
    current.value = undefined
    progress.value = undefined
    result.value = undefined
    paused.value = false
    error.value = ''
    connection.sending = true
    let id: string
    try {
      id = await tasks.submit(input, new AbortController().signal)
    } catch (cause) {
      uncertain.value = !(cause instanceof ApiError && cause.status && cause.status >= 400 && cause.status < 500)
      error.value = explain(cause)
      return
    } finally {
      connection.sending = false
    }
    const job = { id, title }
    history.value = [job, ...history.value.filter(item => item.id !== id)].slice(0, 10)
    await track(job)
  }

  function recover(id: string) {
    return track(history.value.find(job => job.id === id.trim()) ?? { id, title: '按编号查询' })
  }

  return {
    history, current, progress, result, polling, paused, uncertain, error, state, canReport, busy,
    pause, submit, recover,
  }
})

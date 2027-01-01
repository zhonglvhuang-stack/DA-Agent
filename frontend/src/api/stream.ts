import { apiUrl, object, pathId, type JsonObject } from './http'
import { publicText } from '../utils/taskResults'
import { matchesTaskDetails, type TaskSource } from '../utils/detailSource'

export const stages = {
  analysis: '数据画像与质量分析', plan: '治理计划', execution: '工具执行结果',
  verification: '结果验证', conclusion: '治理结论', report: '治理报告',
}
export type Stage = keyof typeof stages
export type Channel = 'connecting' | 'live' | 'retry' | 'fallback' | 'ended'
export interface Message {
  id: string
  index: number
  stage: Stage
  title: string
  round: number
  status: 'running' | 'completed' | 'rejected' | 'needs_review' | 'failed'
  data: JsonObject
  text: string
}
const names = ['message.start', 'message.data', 'message.delta', 'message.end', 'task.end']
function validIndex(n: unknown): n is number {
  return typeof n === 'number' && Number.isSafeInteger(n) && n >= 0
}

// The buffer belongs to a single subscription. Only the native reconnect
// reuses a cursor. A fresh subscription always replays the entire history.
export function subscribe(task: TaskSource, signal: AbortSignal, cards: Message[], change: (value: Channel) => void) {
  const { id } = task
  return new Promise<JsonObject | undefined>((resolve, reject) => {
    if (signal.aborted) return reject(signal.reason)
    if (typeof EventSource === 'undefined') return resolve(undefined)
    let source: EventSource
    try {
      source = new EventSource(apiUrl('/api/tasks/' + pathId(id) + '/stream'))
    } catch { return resolve(undefined) }
    let last = 0
    let closed = false
    let timer: ReturnType<typeof setTimeout>
    const close = () => {
      closed = true
      clearTimeout(timer)
      source.close()
      signal.removeEventListener('abort', abort)
    }
    const abort = () => { close(); reject(signal.reason) }
    const fallback = () => { if (!closed) { close(); resolve(undefined) } }
    function arm(delay: number) {
      clearTimeout(timer)
      timer = setTimeout(fallback, delay)
    }
    signal.addEventListener('abort', abort, { once: true })
    change('connecting')
    arm(15000)
    let opened = false
    source.onopen = () => {
      if (closed) return
      if (!opened) arm(60000)
      opened = true
      change('live')
    }
    source.onerror = () => {
      if (closed) return
      if (source.readyState === EventSource.CLOSED) return fallback()
      // EventSource will reconnect with Last-Event-ID. No parallel request.
      change('retry')
    }
    for (const name of names) source.addEventListener(name, raw => {
      if (closed || signal.aborted || !(raw instanceof MessageEvent)) return
      let e: unknown
      try { e = JSON.parse(raw.data) } catch { return fallback() }
      if (!object(e) || e.task_id !== id) return
      if (e.event !== name || !validIndex(e.event_id) || String(e.event_id) !== raw.lastEventId) return fallback()
      if (e.event_id <= last) return
      if (e.event_id !== last + 1) return fallback()
      last = e.event_id
      arm(60000)
      change('live')
      if (name === 'task.end') {
        close()
        resolve(e)
        return
      }
      const key = publicText(e.message_id)
      if (!key || typeof e.stage !== 'string' || !Object.hasOwn(stages, e.stage)) return fallback()
      const stage = e.stage as Stage
      const card = cards.find(item => item.id === key)
      if (name === 'message.start') {
        if (card) return
        cards.push({
          id: key, stage, round: validIndex(e.round) ? e.round : 0, index: validIndex(e.index) ? e.index : last,
          title: publicText(e.title) || stages[stage], status: 'running', data: {}, text: '',
        })
        cards.sort((a, b) => a.index - b.index)
        return
      }
      if (!card || card.stage !== stage || card.status !== 'running') return fallback()
      if (name === 'message.data') {
        if (!object(e.data) || !matchesTaskDetails([e, e.data], task)) return fallback()
        card.data = { ...card.data, ...e.data }
      } else if (name === 'message.delta') {
        if (typeof e.text === 'string') card.text += e.text
      } else {
        if (typeof e.text === 'string') card.text = e.text
        const status = e.status
        if (status !== 'completed' && status !== 'rejected' && status !== 'needs_review' && status !== 'failed') return fallback()
        card.status = status
      }
    })
  })
}

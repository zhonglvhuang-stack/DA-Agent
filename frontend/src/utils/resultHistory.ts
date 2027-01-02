import { shallowReactive } from 'vue'
import type { JsonObject } from '../api/http'
import type { Target } from '../api/tasks'
import type { Result } from '../types/governance'
import { taskLayers } from './taskResults'
import { matchesTaskDetails } from './detailSource'
import { validReview, type ReviewItem } from './manualReview'

export const resultLabels = {
  anomaly: '异常检测', completion: '缺失补全', controlled: '遮蔽评测',
  diagnose: '数据诊断', governance: '统一治理', other: '任务结果', sample: '合成预演',
}
export interface ResultInfo {
  id: string
  name: string
  mode: keyof typeof resultLabels
  savedAt: number
  summary: string
  target: Target
}
export type SavedResult = ResultInfo & (
  { kind: 'remote', body: JsonObject, truth?: boolean } |
  { kind: 'sample', body: Result }
)

// Archived public results may omit request. The list and the stored body
// must still refer to the same job before viewing or exporting the record.
export function matchesHistorySource(record: SavedResult, item: ResultInfo = record) {
  if (record.kind === 'sample') return true
  const { id, target } = item
  return record.id === id && record.target.caseId === target.caseId &&
    record.target.datasetId === target.datasetId && record.target.sheetIndex === target.sheetIndex &&
    matchesTaskDetails(taskLayers(record.body), { ...target, id })
}

// Keep large prediction matrices out of the list query. The two writes
// commit together, keyed by the backend and immutable task identity.
function openDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('da-agent-results', 1)
    request.onupgradeneeded = () => {
      request.result.createObjectStore('list').createIndex('scope', 'scope')
      request.result.createObjectStore('results')
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

async function transact<T>(mode: IDBTransactionMode, run: (
  list: IDBObjectStore, results: IDBObjectStore, done: (value: T) => void
) => void): Promise<T> {
  const db = await openDatabase()
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction(['list', 'results'], mode)
      let data: T
      tx.oncomplete = () => resolve(data)
      tx.onabort = () => reject(tx.error ?? new Error('未能完成本地操作'))
      try {
        run(tx.objectStore('list'), tx.objectStore('results'), value => { data = value })
      } catch (error) {
        tx.abort()
        reject(error)
      }
    })
  } finally { db.close() }
}

// Refresh, SSE replay, and imports all keep the first copy and its timestamp.
function insertResult(list: IDBObjectStore, results: IDBObjectStore, scope: string, record: SavedResult) {
  const { id, name, mode, savedAt, summary, target } = record
  const key = [scope, id]
  const existing = list.get(key)
  existing.onsuccess = () => {
    const previous = existing.result?.target
    if (previous) {
      if (previous.caseId !== target.caseId || previous.datasetId !== target.datasetId ||
        previous.sheetIndex !== target.sheetIndex) list.transaction.abort()
      return
    }
    try {
      results.add(record, key)
      list.add({ scope, id, name, mode, savedAt, summary, target }, key)
    } catch { list.transaction.abort() }
  }
}

export interface HistoryBatch {
  path: string
  load: () => Promise<SavedResult[]>
}

// Keep v1 databases readable. Task keys have two parts, import receipts
// start with "import", and each manual annotation has a separate five-part key.
function reviewRange(scope: string, id: string, bucket?: string) {
  const prefix = ['manual-v1', scope, id]
  if (bucket != null) prefix.push(bucket)
  return IDBKeyRange.bound(prefix, [...prefix, []])
}

type Identity = Pick<ResultInfo, 'id' | 'target'>
function withTask<T>(scope: string, task: Identity, mode: IDBTransactionMode,
  run: (store: IDBObjectStore, done: (value: T) => void) => void) {
  return transact<T>(mode, (list, results, done) => {
    const lookup = list.get([scope, task.id])
    lookup.onsuccess = () => {
      const saved = lookup.result?.target
      const { caseId, datasetId, sheetIndex } = task.target
      if (!saved || saved.caseId !== caseId || saved.datasetId !== datasetId || saved.sheetIndex !== sheetIndex) {
        list.transaction.abort()
        return
      }
      run(results, done)
    }
  })
}

async function importBatch(scope: string, batch: HistoryBatch) {
  // A separate key outside the [scope, id] namespace survives a deliberate
  // local deletion. Avoid fetching the large response on subsequent visits.
  const receipt = ['import', scope, batch.path]
  const imported = await transact<boolean>('readonly', (_, results, done) => {
    const check = results.get(receipt)
    check.onsuccess = () => done(!!check.result)
  })
  if (imported) return
  const records = await batch.load()
  await transact<void>('readwrite', (list, results) => {
    // Another tab might have finished importing while we downloaded.
    const check = results.get(receipt)
    check.onsuccess = () => {
      if (check.result) return
      for (const record of records) insertResult(list, results, scope, record)
      results.add(true, receipt)
    }
  })
}

export function createHistory(scope: string, onRemoved?: (id: string) => void, batch?: HistoryBatch,
  formatLegacy?: (record: SavedResult) => string) {
  let importing: Promise<void> | undefined
  const summaries = new Map<string, string>()
  const state = shallowReactive({
    reviewRevision: 0,
    readReviews(task: Identity, bucket: string) {
      return withTask<ReviewItem[]>(scope, task, 'readonly', (store, done) => {
        const range = reviewRange(scope, task.id, bucket)
        const keys = store.getAllKeys(range)
        const request = store.getAll(range)
        request.onsuccess = () => {
          const valid = request.result.every((item, i) => {
            const key = keys.result[i]
            return validReview(item) && Array.isArray(key) && key.length === 5 && key[4] === item.key
          })
          if (valid) done(request.result)
          else store.transaction.abort()
        }
      })
    },
    async writeReview(task: Identity, bucket: string, key: string, previous?: ReviewItem, item?: ReviewItem) {
      if (item && (!validReview(item) || item.key !== key)) throw Error('复核记录无效')
      const updated = await withTask<boolean>(scope, task, 'readwrite', (store, done) => {
        const id = ['manual-v1', scope, task.id, bucket, key]
        const read = store.get(id)
        read.onsuccess = () => {
          // An edit in another tab must not silently overwrite this decision.
          const current = read.result
          if ((current != null && (!validReview(current) || current.key !== key)) ||
            current?.updatedAt !== previous?.updatedAt || current?.decision !== previous?.decision ||
            current?.note !== previous?.note) return done(false)
          if (item) store.put(item, id)
          else store.delete(id)
          done(true)
        }
      })
      state.reviewRevision++
      return updated
    },
    importFailed: false,
    hasBatch: !!batch,
    saving: '', saved: '', unsaved: undefined as SavedResult | undefined,
    async save(record: SavedResult) {
      const { id } = record
      state.saving = id
      state.saved = ''
      try {
        await transact<void>('readwrite', (list, results) => insertResult(list, results, scope, record))
        if (state.unsaved?.id === id) state.unsaved = undefined
        if (state.saving === id) state.saved = id
      } catch {
        state.unsaved = record
      } finally {
        if (state.saving === id) state.saving = ''
      }
    },
    async list() {
      if (batch) {
        importing ??= importBatch(scope, batch).then(() => {
          state.importFailed = false
        }).catch(() => {
          state.importFailed = true
          importing = undefined
        })
        await importing
      }
      const items = await transact<ResultInfo[]>('readonly', (list, _, done) => {
        const request = list.index('scope').getAll(scope)
        request.onsuccess = () => done(request.result)
      })
      if (formatLegacy) {
        const legacy = items.filter(item => /^标记 \d+ \/ \d+ 行/.test(item.summary))
        const missing = legacy.filter(item => !summaries.has(item.id))
        if (missing.length) await transact<void>('readonly', (_, results) => {
          for (const { id } of missing) {
            const request = results.get([scope, id])
            request.onsuccess = () => {
              if (request.result) summaries.set(id, formatLegacy(request.result))
            }
          }
        })
        for (const item of legacy) item.summary = summaries.get(item.id) ?? item.summary
      }
      return items.sort((a, b) => b.savedAt - a.savedAt)
    },
    read(id: string) {
      return transact<SavedResult | undefined>('readonly', (_, results, done) => {
        const request = results.get([scope, id])
        request.onsuccess = () => done(request.result)
      })
    },
    async remove(id: string) {
      await transact<void>('readwrite', (list, results) => {
        list.delete([scope, id])
        results.delete([scope, id])
        results.delete(reviewRange(scope, id))
      })
      state.reviewRevision++
      if (state.saved === id) state.saved = ''
      summaries.delete(id)
      onRemoved?.(id)
    },
  })
  return state
}
export type ResultHistory = ReturnType<typeof createHistory>

export function exportResult(record: SavedResult) {
  const file = new Blob([JSON.stringify(record, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(file)
  const a = document.createElement('a')
  a.href = url
  a.download = 'DA-Agent-result-' + record.id.replace(/[^a-zA-Z0-9._-]/g, '_').slice(0, 100) + '.json'
  try { a.click() } finally { setTimeout(() => URL.revokeObjectURL(url), 1500) }
}

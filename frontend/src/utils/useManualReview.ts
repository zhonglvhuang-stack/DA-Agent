import { computed, ref, shallowRef, watch, type ComputedRef } from 'vue'
import type { AlertRow } from './anomalies'
import { manualCounts, reviewExport, reviewable, type Decision, type ReviewItem, type ReviewTask } from './manualReview'

export interface ReviewScope { task: ReviewTask, bucket: string, method: string }
export interface ReviewChange {
  previous?: ReviewItem
  decision?: Decision
  note: string
  advance?: boolean
}

export function useManualReview(scope: ComputedRef<ReviewScope | undefined>, alerts: ComputedRef<AlertRow[]>) {
  const queue = computed(() => scope.value ? alerts.value.filter(reviewable) : [])
  const saved = shallowRef(new Map<string, ReviewItem>())
  const counts = computed(() => manualCounts(queue.value, saved.value))
  const loading = ref(false)
  const saving = ref(false)
  const error = ref('')
  let revision = 0

  async function load() {
    const current = scope.value
    const ticket = ++revision
    error.value = ''
    loading.value = !!current && !!queue.value.length
    if (!current || !loading.value) return
    try {
      const reviews = await current.task.archive.readReviews(current.task, current.bucket)
      if (ticket !== revision) return
      saved.value = new Map(reviews.map(item => [item.key, item]))
    } catch {
      if (ticket === revision) {
        saved.value = new Map()
        error.value = '无法读取本地复核，请确认历史结果仍在，且浏览器允许本地存储。'
      }
    } finally {
      if (ticket === revision) loading.value = false
    }
  }
  watch([scope, queue], () => {
    saved.value = new Map()
    saving.value = false
    void load()
  }, { immediate: true })
  // The current task and its history dialog can be mounted simultaneously.
  watch(() => scope.value?.task.archive.reviewRevision, () => {
    if (!saving.value) void load()
  }, { flush: 'sync' })

  async function change(row: AlertRow, change: ReviewChange) {
    const current = scope.value
    if (!current || error.value || loading.value || saving.value || !reviewable(row)) return '当前无法复核，请重试。'
    const { decision, note, previous } = change
    const item = decision ? { key: row.key, decision, note: note.trim(), updatedAt: Date.now() } : undefined
    saving.value = true
    try {
      const updated = await current.task.archive.writeReview(current.task, current.bucket, row.key, previous, item)
      if (current !== scope.value) return '任务已切换。'
      if (!updated) {
        await load()
        return '复核记录已在其他页面更新。请核对最新结论后再保存。'
      }
      const next = new Map(saved.value)
      if (item) next.set(row.key, item)
      else next.delete(row.key)
      saved.value = next
      return ''
    } catch {
      return '复核未保存。请检查本地存储空间和任务记录后重试。'
    } finally {
      if (scope.value === current) saving.value = false
    }
  }

  async function download(format: 'csv' | 'json', label: (row: AlertRow) => string) {
    if (!scope.value || saving.value || loading.value || error.value) return
    const current = scope.value
    // Recheck the same local task before exporting, including edits in other tabs.
    await load()
    if (current !== scope.value || loading.value || error.value || counts.value.total === counts.value.pending) return
    const { task, method } = current
    const data = reviewExport(task, method, queue.value, saved.value, label, format)
    const type = format === 'json' ? 'application/json' : 'text/csv;charset=utf-8'
    const url = URL.createObjectURL(new Blob([data], { type }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'DA-Agent-reviews-' + task.id.replace(/[^a-zA-Z0-9._-]/g, '_').slice(0, 100) + '.' + format
    try { a.click() } finally { setTimeout(() => URL.revokeObjectURL(url), 1500) }
  }

  return { counts, saved, loading, saving, error, load, change, download }
}

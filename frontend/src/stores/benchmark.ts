import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import type { BenchmarkBatch } from '../types/benchmark'
import { parseBatch } from '../utils/benchmark'
import { sampleBatch } from '../mocks/benchmark'
import { standalone } from './connection'

export const useBenchmark = defineStore('benchmark', () => {
  const batches = shallowRef<BenchmarkBatch[]>([])
  const selected = ref(0)
  const sample = ref(standalone)
  const busy = ref(false)
  const error = ref('')
  const batch = computed(() => sample.value ? sampleBatch : batches.value[selected.value])
  let revision = 0

  function clear() {
    revision++
    busy.value = sample.value = false
    error.value = ''
    selected.value = 0
    batches.value = []
  }
  async function read(file: File) {
    if (standalone) return
    const current = ++revision
    busy.value = true
    sample.value = false
    error.value = ''
    batches.value = []
    selected.value = 0
    try {
      if (!/\.json$/i.test(file.name) || !file.size || file.size > 10 * 1024 * 1024) {
        error.value = '请选择非空且不超过 10 MiB 的 JSON 文件。'
        return
      }
      const text = await file.text()
      if (current !== revision) return
      const value = JSON.parse(text)
      const items = Array.isArray(value?.batches) ? value.batches : [value]
      if (!items.length || items.length > 50) throw new Error()
      const loaded: BenchmarkBatch[] = items.map(parseBatch)
      batches.value = loaded
      selected.value = 0
    } catch {
      if (current === revision) error.value = '读取失败，请核对 JSON 格式和 cases 数组。支持单批次或 batches 数组。'
    } finally {
      if (current === revision) busy.value = false
    }
  }
  function toggleSample() {
    sample.value = !sample.value
    error.value = ''
  }
  return { batches, selected, batch, sample, busy, error, read, clear, toggleSample }
})

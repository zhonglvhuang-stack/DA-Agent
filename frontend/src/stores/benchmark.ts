import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import type { BenchmarkBatch } from '../types/benchmark'
import { parseBatch } from '../utils/benchmark'
import { BaselineError } from '../utils/baseline'
import { sampleBatch } from '../mocks/benchmark'
import { standalone } from './connection'

export const useBenchmark = defineStore('benchmark', () => {
  const batches = shallowRef<BenchmarkBatch[]>([])
  const selected = ref(0)
  const sample = ref(standalone)
  const busy = ref(false)
  const error = ref('')
  const preset = !standalone && document.getElementById('da-benchmark')?.textContent
  const usingPreset = ref(false)
  const batch = computed(() => sample.value ? sampleBatch : batches.value[selected.value])
  let revision = 0

  function clear() {
    revision++
    usingPreset.value = busy.value = sample.value = false
    error.value = ''
    selected.value = 0
    batches.value = []
  }
  function showPreset() {
    if (!preset) return
    clear()
    try {
      const data = parseBatch(JSON.parse(preset))
      if (!data.baseline) throw Error()
      batches.value = [data]
      usingPreset.value = true
    } catch {
      error.value = '预置基线未通过校验，请重新读取完整的 summary.json。'
    }
  }
  showPreset()
  async function read(file: File) {
    if (standalone) return
    const current = ++revision
    busy.value = true
    usingPreset.value = sample.value = false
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
    } catch (cause) {
      if (current === revision) error.value = cause instanceof BaselineError ? '读取失败。' + cause.message
        : '读取失败，请核对 JSON 格式。支持 by_case 汇总、cases 批次或 batches 数组。'
    } finally {
      if (current === revision) busy.value = false
    }
  }
  function toggleSample() {
    sample.value = !sample.value
    error.value = ''
  }
  return { batches, selected, batch, sample, busy, error, read, clear, toggleSample,
    hasPreset: !!preset, usingPreset, showPreset }
})

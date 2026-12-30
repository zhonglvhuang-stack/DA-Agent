import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import { preview, upload, type Dataset, type Preview } from '../api/datasets'
import { explain } from '../api/http'

export const useDataset = defineStore('dataset', () => {
  const active = ref(false)
  const file = shallowRef<File>()
  const meta = shallowRef<Dataset>()
  const data = shallowRef<Preview>()
  const index = ref<number>()
  const busy = ref<'upload' | 'preview'>()
  const error = ref('')
  const ready = computed(() => !!data.value?.modes.some(m => ['diagnose', 'anomaly', 'completion', 'governance'].includes(m)) && !busy.value)
  let pending: AbortController | undefined

  function reset() {
    pending?.abort()
    pending = undefined
    busy.value = undefined
    data.value = meta.value = file.value = undefined
    index.value = undefined
    error.value = ''
  }
  function rejectSelection() {
    reset()
    error.value = '每次只能选择一个文件。'
  }
  async function load(id: string, sheet?: number) {
    pending?.abort()
    const controller = pending = new AbortController()
    data.value = undefined
    index.value = sheet
    busy.value = 'preview'
    error.value = ''
    try {
      const result = await preview(id, sheet, controller.signal)
      if (controller.signal.aborted) return
      meta.value = data.value = result
    } catch (cause) {
      if (!controller.signal.aborted) error.value = explain(cause)
    } finally {
      if (controller === pending) { busy.value = undefined; pending = undefined }
    }
  }
  async function select(item: File, sheet?: number) {
    reset()
    file.value = item
    index.value = sheet
    const controller = pending = new AbortController()
    busy.value = 'upload'
    try {
      const result = await upload(item, sheet, controller.signal)
      if (controller.signal.aborted) return
      meta.value = result
      await load(result.id, result.sheet)
    } catch (cause) {
      if (!controller.signal.aborted) error.value = explain(cause)
    } finally {
      if (controller === pending) { busy.value = undefined; pending = undefined }
    }
  }
  return { active, file, meta, data, index, busy, error, ready, load, select, reset, rejectSelection }
})

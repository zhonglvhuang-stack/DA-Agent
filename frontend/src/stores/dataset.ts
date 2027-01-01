import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import { preview, upload, type Dataset, type Preview } from '../api/datasets'
import { explain } from '../api/http'
import { dcaSamples } from '../utils/dcaSamples'
import { jsonDataset } from '../utils/datasetFormat'

export const useDataset = defineStore('dataset', () => {
  const active = ref(false)
  // A preset uses the dataset API, but stays in the preset picker even while
  // its preview is loading or the backend rejects an expired file.
  const presets = dcaSamples()
  const preset = shallowRef<typeof presets[number]>()
  const manualUpload = computed(() => active.value && !preset.value)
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
    preset.value = undefined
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
    const expected = presets.find(item => item.id === id)
    preset.value = expected
    data.value = undefined
    index.value = sheet
    busy.value = 'preview'
    error.value = ''
    try {
      const result = await preview(id, sheet, controller.signal)
      if (controller.signal.aborted) return
      if (meta.value?.id === id && meta.value.filename !== result.filename &&
          (jsonDataset(meta.value.filename) || jsonDataset(result.filename))) {
        error.value = '预览文件与上传文件不一致，请重新选择文件。'
        return
      }
      if (expected && (result.filename !== expected.filename || result.rows !== expected.rows || result.columns !== expected.columns)) {
        error.value = '样例名称或行列数与目录不一致，请核对当前后端的文件编号。'
        return
      }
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
  return { active, presets, preset, manualUpload, file, meta, data, index, busy, error, ready, load, select, reset, rejectSelection }
})

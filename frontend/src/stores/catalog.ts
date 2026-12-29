import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { getCases, getHealth, getModels, missingRates, rateHint, wireMode, type ModelDirectory, type RemoteCase } from '../api/catalog'
import { explain } from '../api/http'
import type { Mode } from '../types/governance'
import { useConnection } from './connection'
import { useDataset } from './dataset'
import type { TaskRequest } from '../api/tasks'

export const useCatalog = defineStore('remote-catalog', () => {
  const connection = useConnection()
  const dataset = useDataset()
  const cases = shallowRef<RemoteCase[]>([])
  const directory = shallowRef<ModelDirectory>({ models: [], defaultId: '' })
  const health = shallowRef<Awaited<ReturnType<typeof getHealth>>>()
  const errors = ref<string[]>([])
  const loading = computed(() => connection.state === 'loading')
  const caseId = ref('')
  const mode = ref<Mode>('diagnose')
  const modelId = ref('')
  const goal = ref('')
  const missingRate = ref('')
  const rate = computed(() => missingRates.find(value => String(value) === missingRate.value))
  const seed = ref('')
  const notice = ref('')
  const current = computed(() => cases.value.find(item => item.id === caseId.value))
  const defaultModel = computed(() => directory.value.models.find(item => item.id === directory.value.defaultId))
  const selected = computed(() => modelId.value ? directory.value.models.find(item => item.id === modelId.value) : defaultModel.value)
  const ready = computed(() => !loading.value && selected.value?.configured === true &&
    (dataset.active ? dataset.ready && mode.value === 'diagnose' : !!current.value?.modes.includes(mode.value)))
  let pending: AbortController | undefined

  function selectCase(id: string) {
    const autofill = !goal.value.trim() || goal.value === current.value?.goal
    caseId.value = id
    if (dataset.active) { mode.value = 'diagnose'; return }
    if (autofill) goal.value = current.value?.goal ?? ''
    const available = current.value?.modes ?? []
    if (!available.includes(mode.value)) mode.value = available[0] ?? 'diagnose'
  }

  function reset() {
    dataset.reset()
    dataset.active = false
    mode.value = 'diagnose'
    selectCase(cases.value.find(item => item.modes.length)?.id ?? '')
    modelId.value = ''
    goal.value = missingRate.value = seed.value = notice.value = ''
  }

  function stop() {
    pending?.abort()
    pending = undefined
  }

  async function refresh() {
    stop()
    const controller = new AbortController()
    pending = controller
    connection.state = 'loading'
    errors.value = []
    const [service, samples, models] = await Promise.allSettled([
      getHealth(controller.signal), getCases(controller.signal), getModels(controller.signal),
    ])
    if (controller.signal.aborted) return
    pending = undefined
    health.value = service.status === 'fulfilled' ? service.value : undefined
    cases.value = samples.status === 'fulfilled' ? samples.value : []
    directory.value = models.status === 'fulfilled' ? models.value : { models: [], defaultId: '' }
    if (service.status === 'rejected') errors.value.push('健康检查失败，' + explain(service.reason))
    else if (service.value.status !== 'ok') errors.value.push('服务状态为 ' + service.value.status + '，请确认后端是否可用。')
    if (samples.status === 'rejected') errors.value.push('案例读取失败，' + explain(samples.reason))
    else if (!samples.value.some(item => item.modes.length)) errors.value.push('后端尚无支持当前运行模式的案例。')
    if (models.status === 'rejected') errors.value.push('模型读取失败，' + explain(models.reason))
    else if (!models.value.models.some(item => item.configured)) errors.value.push('暂无可选模型，请由管理员检查或添加 API。')
    if (samples.status === 'fulfilled') {
      const first = cases.value.find(item => item.modes.length)?.id ?? ''
      if (caseId.value && !current.value) {
        notice.value = '原案例已不可用，请重新选择案例。'
        selectCase('')
      } else selectCase(caseId.value || first)
    }
    if (models.status === 'fulfilled' && modelId.value && !selected.value?.configured) {
      modelId.value = ''
      notice.value = '原模型已不可用，请在提交前重新确认运行模型。'
    }
    const failures = [service, samples, models].filter(item => item.status === 'rejected')
    if (failures.length === 3 && new Set(failures.map(item => explain(item.reason))).size === 1) {
      errors.value = [explain(failures[0].reason)]
    }
    connection.state = failures.length === 3 ? 'error' : errors.value.length ? 'partial' : 'ready'
  }

  const validation = computed(() => {
    if (!ready.value) return '请选择可用的案例、运行模式和模型。'
    if ((!dataset.active && !goal.value.trim()) || Array.from(goal.value.trim()).length > 500) return '请填写 1 至 500 个字符的治理目标。'
    if (mode.value === 'impute') {
      if (missingRate.value !== '' && rate.value === undefined) return rateHint
      if (seed.value && !Number.isSafeInteger(Number(seed.value))) return '随机种子应为整数。'
    }
    return ''
  })
  function payload(): TaskRequest {
    if (dataset.active) {
      const sheet = dataset.data?.sheet
      return { dataset_id: dataset.data?.id ?? '', ...(sheet != null ? { sheet_index: sheet } : {}),
        mode: 'diagnose', goal: goal.value.trim() || '检查缺失值、重复记录和数值离群点', params: {},
        ...(modelId.value ? { model_id: modelId.value } : {}) }
    }
    const params = {
      ...(rate.value !== undefined ? { missing_rate: rate.value } : {}),
      ...(seed.value ? { seed: Number(seed.value) } : {}),
    }
    return {
      case_id: caseId.value, mode: wireMode[mode.value], goal: goal.value.trim(),
      ...(modelId.value ? { model_id: modelId.value } : {}),
      ...(mode.value === 'impute' && Object.keys(params).length ? { params } : {}),
    }
  }

  return {
    cases, directory, health, errors, loading, caseId, mode, modelId, goal, missingRate, seed, notice,
    current, defaultModel, selected, ready, selectCase, reset, refresh, stop, validation, payload,
  }
})

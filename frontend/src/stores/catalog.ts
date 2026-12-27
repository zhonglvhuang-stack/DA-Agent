import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { getCases, getHealth, getModels, wireMode, type ModelDirectory, type RemoteCase } from '../api/catalog'
import { explain } from '../api/http'
import type { Mode } from '../types/governance'
import { useConnection } from './connection'

export const useCatalog = defineStore('remote-catalog', () => {
  const connection = useConnection()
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
  const seed = ref('')
  const notice = ref('')
  const current = computed(() => cases.value.find(item => item.id === caseId.value))
  const defaultModel = computed(() => directory.value.models.find(item => item.id === directory.value.defaultId))
  const selected = computed(() => modelId.value ? directory.value.models.find(item => item.id === modelId.value) : defaultModel.value)
  const ready = computed(() => !loading.value && !!current.value?.modes.includes(mode.value) && selected.value?.configured === true)
  let pending: AbortController | undefined

  function selectCase(id: string) {
    caseId.value = id
    const available = current.value?.modes ?? []
    if (!available.includes(mode.value)) mode.value = available[0] ?? 'diagnose'
  }

  function reset() {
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
    if (!goal.value.trim() || Array.from(goal.value.trim()).length > 500) return '请填写 1 至 500 个字符的治理目标。'
    if (mode.value === 'impute') {
      const rate = Number(missingRate.value)
      if (missingRate.value && !(rate >= 0 && rate <= 1)) return '缺失比例应在 0 到 1 之间。'
      if (seed.value && !Number.isSafeInteger(Number(seed.value))) return '随机种子应为整数。'
    }
    return ''
  })
  function payload() {
    const params = {
      ...(missingRate.value ? { missing_rate: Number(missingRate.value) } : {}),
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

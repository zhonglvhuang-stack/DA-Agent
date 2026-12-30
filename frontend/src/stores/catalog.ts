import { computed, ref, shallowRef, watch } from 'vue'
import { defineStore } from 'pinia'
import { getCases, getHealth, getModels, missingRates, wireMode, type ModelDirectory, type RemoteCase } from '../api/catalog'
import { explain } from '../api/http'
import { useConnection } from './connection'
import { useDataset } from './dataset'
import type { TaskRequest } from '../api/tasks'

const uploadChoices = [
  { id: 'governance', mode: 'governance', title: '统一数据治理' },
  { id: 'anomaly', mode: 'anomaly', title: '异常检测' },
  { id: 'diagnose', mode: 'diagnose', title: '规则诊断' },
  { id: 'completion', mode: 'completion', title: '真实缺失补全' },
  { id: 'controlled', mode: 'completion', title: '遮蔽评测' },
] as const
type UploadChoice = typeof uploadChoices[number]['id']

export const useCatalog = defineStore('remote-catalog', () => {
  const connection = useConnection()
  const dataset = useDataset()
  const cases = shallowRef<RemoteCase[]>([])
  const directory = shallowRef<ModelDirectory>({ models: [], defaultId: '' })
  const health = shallowRef<Awaited<ReturnType<typeof getHealth>>>()
  const errors = ref<string[]>([])
  const loading = computed(() => connection.state === 'loading')
  const caseId = ref('')
  const modelOverride = ref<string>()
  const modelId = computed({
    get: () => modelOverride.value ?? (dataset.preset
      ? directory.value.models.find(m => m.id === 'deepseekv4.1-flash' && m.configured)?.id ?? '' : ''),
    set: (value: string) => { modelOverride.value = value },
  })
  const goal = ref('')
  const numeric = ref<string[]>([])
  const label = ref('')
  const operation = ref<UploadChoice>()
  const choices = computed(() => uploadChoices.filter(c => dataset.data?.modes.includes(c.mode)))
  const selectedOperation = computed(() => choices.value.find(c => c.id === operation.value) ?? choices.value[0])
  const controlled = computed(() => dataset.active && selectedOperation.value?.id === 'controlled')
  const rate = ref<typeof missingRates[number]>(0.2)
  const seed = ref('42')
  const rank = ref('')
  const iterations = ref('')
  const maxRank = computed(() => Math.min(200, dataset.data?.rows ?? 0, numeric.value.length || dataset.data?.numeric.length || 0))
  const notice = ref('')
  const current = computed(() => cases.value.find(item => item.id === caseId.value))
  const defaultModel = computed(() => directory.value.models.find(item => item.id === directory.value.defaultId))
  const selected = computed(() => modelId.value ? directory.value.models.find(item => item.id === modelId.value) : defaultModel.value)
  // Use exactly one declared backend capability. Never turn a normal run into
  // an artificial masking experiment or automatically submit a second task.
  const mode = computed(() => {
    const source = current.value
    if (dataset.active) return selectedOperation.value?.mode
    const available = source?.modes.map(m => wireMode[m]) ?? []
    if (source?.unified) return 'governance'
    if (available.includes('anomaly')) return 'anomaly'
    if (available.includes('diagnose')) return 'diagnose'
    return undefined
  })
  const scope = computed(() => {
    switch (mode.value) {
      case 'governance': return '同一任务依次诊断、检测异常、按需补全、验证并生成报告。异常只标记，原值保留。'
      case 'anomaly': return '本次请求先诊断再检测异常，验证后生成报告。当前服务暂不支持检测后连续补全。'
      case 'diagnose': return dataset.active && choices.value.length > 1 ? '仅执行规则诊断、验证与报告，不修改数据。'
        : '当前数据仅支持规则诊断、验证与报告。独立异常检测和缺失补全未启用。'
      case 'completion': return controlled.value ? '临时遮蔽已知值，仅在有真值的遮蔽位置计算误差。原始文件保持不变。'
        : '仅预测所选列的原始缺失值。无对照真值，不计算误差。原始文件保持不变。'
      default: return !dataset.active && current.value?.modes.includes('impute')
        ? '此案例仅支持遮蔽实验。请前往算法实验，或选择其他案例。' : ''
    }
  })
  const defaultGoal = computed(() => {
    if (controlled.value) return '人工遮蔽已知值并评估补全误差，仅对遮蔽且有真值的位置评分。'
    if (mode.value === 'anomaly') return '先执行规则诊断，再使用独立异常检测工具标记可疑记录。保留原值，验证结果并生成报告。'
    if (mode.value === 'completion') {
      const filename = dataset.preset?.filename
      if (filename === 'A_data.csv' || filename === 'AAL_data.csv') {
        return '请对照原表核实 2017-07-31（源行号 1251）同一行的 Open 和 Low 两处空值。本次没有人工遮蔽。仅补全原始缺失位置，保留包括离群值在内的全部观测，验证结果并报告预测价格是否符合当日高低价约束。'
      }
      return '仅补全原始缺失位置，保留所有观测值，验证结果并生成报告。'
    }
    if (mode.value === 'diagnose') return dataset.active ? '检查缺失值、重复记录和数值离群点' : '诊断缺失值、重复记录和数值离群点，验证结果并生成报告。'
    return '先诊断数据质量，再检测并标记异常，仅补全原始缺失值，最后验证结果并生成治理报告。'
  })
  const ready = computed(() => !loading.value && selected.value?.configured === true && !!mode.value &&
    (!dataset.active || dataset.ready))
  watch(() => dataset.data, () => { operation.value = undefined }, { flush: 'sync' })
  watch([() => dataset.data, operation], () => {
    numeric.value = []; label.value = ''; rank.value = ''; iterations.value = ''
    rate.value = 0.2; seed.value = '42'
  }, { flush: 'sync' })
  watch(defaultGoal, (_, previous) => {
    if (goal.value === previous) goal.value = ''
  }, { flush: 'sync' })
  let pending: AbortController | undefined

  function selectCase(id: string) {
    const autofill = !goal.value.trim() || goal.value === current.value?.goal
    caseId.value = id
    if (dataset.active) return
    if (autofill) goal.value = current.value?.goal ?? ''
  }

  function reset() {
    dataset.reset()
    dataset.active = false
    selectCase(cases.value.find(item => item.modes.length)?.id ?? '')
    modelOverride.value = undefined
    goal.value = notice.value = ''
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
    else if (!samples.value.some(item => item.modes.length)) errors.value.push('后端尚无可用案例。')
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
    if (!ready.value) return '请选择可用的数据和模型。'
    if (Array.from(goal.value.trim()).length > 500) return '治理目标不能超过 500 个字符。'
    if (dataset.active && mode.value === 'anomaly' && label.value && numeric.value.includes(label.value)) return '标签列不能同时作为检测特征。'
    if (dataset.active && mode.value === 'completion') {
      if (maxRank.value < 2) return '补全至少需要两行、两列数值，请核对工作表和选列。'
      const integer = (s: string, min: number, max: number) => /^\d+$/.test(s) && Number(s) >= min && Number(s) <= max
      if (rank.value && !integer(rank.value, 1, maxRank.value)) return '补全秩应为 1 至 ' + maxRank.value + ' 的整数。'
      if (iterations.value && !integer(iterations.value, 1, 1000)) return '最大迭代次数应为 1 至 1000 的整数。'
      if (!integer(seed.value, 0, 4294967295)) return '随机种子应为 0 至 4294967295 的整数。'
    }
    return ''
  })
  const params = computed(() => {
    if (!dataset.active || (mode.value !== 'anomaly' && mode.value !== 'completion')) return {}
    return {
      ...(numeric.value.length ? { numeric_columns: [...numeric.value] } : {}),
      ...(mode.value === 'anomaly' && label.value ? { label_column: label.value } : {}),
      ...(mode.value === 'completion' && rank.value ? { rank: Number(rank.value) } : {}),
      ...(mode.value === 'completion' && iterations.value ? { n_iter_max: Number(iterations.value) } : {}),
      ...(mode.value === 'completion' && (controlled.value || seed.value !== '42') ? { seed: Number(seed.value) } : {}),
      ...(controlled.value ? { missing_rate: rate.value } : {}),
    }
  })
  function payload(): TaskRequest {
    const common = { goal: goal.value.trim() || defaultGoal.value, ...(modelId.value ? { model_id: modelId.value } : {}) }
    if (!mode.value) throw new Error('当前数据没有可用的治理能力')
    if (dataset.active) {
      const sheet = dataset.data?.sheet
      return { ...common, dataset_id: dataset.data?.id ?? '', ...(sheet != null ? { sheet_index: sheet } : {}),
        mode: mode.value, params: params.value }
    }
    return { ...common, case_id: caseId.value, mode: mode.value }
  }

  return {
    choices, operation, selectedOperation, controlled, rate, seed, rank, iterations, maxRank,
    cases, directory, health, errors, loading, caseId, mode, modelId, goal, defaultGoal, scope, numeric, label, params, notice,
    current, defaultModel, selected, ready, selectCase, reset, refresh, stop, validation, payload,
  }
})

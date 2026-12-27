import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

export const examples = ['电商订单数据集', '城市空气质量数据集', '零售门店销售数据集']
export const modes = [
  { id: 'diagnose', name: '真实诊断', description: '识别数据质量问题',
    example: '检查关键字段的缺失、重复和格式错误，并标记对应记录。' },
  { id: 'impute', name: '缺失补全', description: '推算并填补缺失值',
    example: '找出缺失率较高的数值字段，比较补全前后的数据分布。' },
  { id: 'outlier', name: '异常检测', description: '定位异常数据记录',
    example: '识别明显偏离正常范围的数值，保留原始记录供人工复核。' },
] as const

type Mode = typeof modes[number]['id']
export interface PreviewRecord {
  dataset: string
  mode: Mode
  goal: string
  time: number
}

// Keep drafts and previews in memory until the team agrees on the API.
export const useWorkbench = defineStore('workbench', () => {
  const dataset = ref(examples[0])
  const mode = ref<Mode>('diagnose')
  const goal = ref('')
  const selection = computed(() => modes.find(item => item.id === mode.value)!)
  const history = ref<PreviewRecord[]>([])
  const stage = ref<number | null>(null)

  function setDraft(record?: PreviewRecord) {
    dataset.value = record?.dataset ?? examples[0]
    mode.value = record?.mode ?? 'diagnose'
    goal.value = record?.goal ?? ''
    stage.value = null
  }

  function start() {
    history.value.unshift({ dataset: dataset.value, mode: mode.value, goal: goal.value.trim(), time: Date.now() })
    history.value = history.value.slice(0, 10)
    stage.value = 0
  }

  return { dataset, mode, goal, selection, history, stage, setDraft, start }
})

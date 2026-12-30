import { computed } from 'vue'
import { object, type JsonObject } from '../api/http'
import { useTasks } from '../stores/tasks'
import { taskLayers } from './taskResults'
import { backendExperiments } from './backendCharts'
import { reviewText } from './reviewCounts'
import { remoteSteps } from './flow'

function count(value: unknown) {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : undefined
}

function rowCount(profile?: JsonObject) {
  return count(profile?.row_count ?? profile?.rows ?? profile?.total_rows)
}

// Keep all dashboard figures within the current, source-checked task. Only
// numeric profile metadata may be shown while the final result is pending.
export function useTaskFlow() {
  const tasks = useTasks()
  const layers = computed(() => tasks.state === 'complete' && tasks.result ? taskLayers(tasks.result) : [])
  const steps = computed(() => {
    const progress = tasks.progress
    const items = remoteSteps(layers.value, progress?.stage, tasks.state, tasks.paused, {
      mode: progress?.mode, execution: progress?.execution, messages: tasks.cards, polling: tasks.polling,
      canReport: tasks.canReport, downloads: !!tasks.downloads,
    })
    if (!tasks.current || tasks.state === 'review' || tasks.state === 'failed') return items
    const profile = layers.value.map(v => v.profile ?? v.data_profile).find(object)
    const analysis = tasks.cards.find(card => card.stage === 'analysis')
    const rows = rowCount(profile) ?? rowCount(analysis?.data)
    if (rows != null) items[0].summary = rows + ' 行数据'
    if (tasks.state !== 'complete' || !tasks.result) return items
    const missing = profile?.missing
    if (object(missing) && Object.keys(missing).length && Object.values(missing).every(v => count(v) != null)) {
      const n = Object.values(missing).reduce<number>((sum, v) => sum + Number(v), 0)
      items[0].detail = '画像记录缺失 ' + n + ' 处。' + items[0].detail
    }
    const { detectors, fills } = backendExperiments(tasks.result)
    if (detectors.length === 1 && items[1].state === 'done') {
      const points = detectors[0].points
      const unique = new Set(points.map(p => JSON.stringify([p.file, p.id])))
      const checks = detectors[0].checks
      if (checks) {
        items[1].checks = checks
        items[1].summary = reviewText(checks)
      } else if (checks === null) {
        items[1].summary = '核查统计待确认'
      } else if (points.length && unique.size === points.length && points.every(p => p.flagged != null)) {
        items[1].summary = '标记 ' + points.filter(p => p.flagged).length + ' / ' + points.length + ' 行'
      }
    }
    const completed = layers.value.flatMap(layer => [layer, layer.completion, layer.imputation]).filter(object)
      .find(item => count(item.imputed_cell_count) != null)
    if (items[2].state === 'done') {
      if (completed) {
        const masked = completed.mode === 'controlled_completion'
        items[2].summary = (masked ? '预测 ' : '补全 ') + completed.imputed_cell_count + ' 处'
        if (masked && count(completed.n_evaluated) != null) items[2].summary += '，参评 ' + completed.n_evaluated + ' 处'
      } else if (fills.length === 1) items[2].summary = '返回 ' + fills[0].cells.length + ' 个位置'
    }
    const checked = progress?.execution.verification ?? []
    if (checked.length && items[3].state === 'done') {
      items[3].summary = checked.filter(c => c.status === 'passed').length + ' / ' + checked.length + ' 项通过'
    }
    if (tasks.canReport && tasks.downloads) {
      items[4].summary = [tasks.downloads.json && 'JSON', tasks.downloads.md && 'Markdown',
        tasks.downloads.xlsx && 'Excel'].filter(Boolean).join(' · ')
    }
    return items
  })
  return steps
}

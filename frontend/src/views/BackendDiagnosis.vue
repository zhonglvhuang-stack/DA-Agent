<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { timeline } from '../api/tasks'
import { explain, object } from '../api/http'
import type { Execution } from '../types/diagnosis'
import { useRoute } from 'vue-router'
import { useTasks } from '../stores/tasks'
import { useDataset } from '../stores/dataset'
import { backendDiagnosis } from '../utils/backendDiagnosis'
import { overview } from '../utils/diagnosis'
import { taskSections } from '../utils/taskSections'
import { publicText, taskLayers } from '../utils/taskResults'
import DiagnosticIssues from '../components/DiagnosticIssues.vue'
import IqrSummary from '../components/IqrSummary.vue'
import ExecutionTimeline from '../components/ExecutionTimeline.vue'
import TaskResultBlock from '../components/TaskResultBlock.vue'

import { backendExperiments, backendProfile } from '../utils/backendCharts'
const AnomalyPanel = defineAsyncComponent(() => import('../components/AnomalyPanel.vue'))
const tasks = useTasks()
const reviewTask = computed(() => tasks.current && tasks.state === 'complete'
  ? { archive: tasks.archive, id: tasks.current.id, target: tasks.current } : undefined)
const runs = computed(() => tasks.state === 'complete' && tasks.result ? backendExperiments(tasks.result).detectors : [])
const profile = computed(() => tasks.state === 'complete' && tasks.result ? backendProfile(tasks.result) : undefined)
const fieldOrder = computed(() => profile.value?.fields.map(field => field.name))
const total = computed(() => {
  if (!tasks.result || tasks.state !== 'complete') return
  if (profile.value?.total != null) return profile.value.total
  const report = taskLayers(tasks.result).find(v => v.verified === true && Array.isArray(v.predictions))
  if (report && runs.value.length && Array.isArray(report.predictions)) return report.predictions.length
})
const dataset = useDataset()
const route = useRoute()
const tab = ref(route.query.tab === 'anomalies' ? 3 : route.query.tab === 'execution' || tasks.polling ? 2 : 0)
const history = shallowRef<Execution>()
const busy = ref(false)
const warning = ref('')
let pending: AbortController | undefined
function clearHistory() {
  pending?.abort()
  pending = undefined
  history.value = undefined
  warning.value = ''
  busy.value = false
}
watch(() => [tasks.current, tasks.progress], clearHistory, { flush: 'sync' })
onBeforeUnmount(clearHistory)
async function loadHistory() {
  if (busy.value || !tasks.current || !tasks.progress) return
  const job = tasks.current
  pending = new AbortController()
  const { signal } = pending
  busy.value = true
  warning.value = ''
  try {
    const updated = await timeline(job.id, signal, job, tasks.progress)
    if (!signal.aborted) history.value = updated
  } catch (error) {
    if (!signal.aborted) warning.value = explain(error)
  } finally {
    if (!signal.aborted) busy.value = false
  }
}
const model = computed(() => {
  const preview = dataset.active && tasks.state === 'complete' && dataset.data &&
    tasks.current?.datasetId === dataset.data.id && tasks.current.sheetIndex === dataset.data.sheet
    ? dataset.data : undefined
  return backendDiagnosis(tasks.result, tasks.state === 'review', preview)
})
const metrics = computed(() => overview(model.value.data))
const iqrRows = computed(() => ({ ...model.value.data, issues: model.value.iqr.located }))
const fields = computed(() => {
  const layers = tasks.result ? taskLayers(tasks.result) : []
  const names = [...new Set(layers.flatMap(layer => Object.keys(layer)))]
  const rows = layers.find(layer => Array.isArray(layer.anomalies))?.anomalies
  const ids = Array.isArray(rows) ? rows.slice(0, 20).filter(object)
    .map(row => publicText(row.row_id ?? row.source_row_id)).filter(Boolean) : []
  return { names, ids }
})
const extra = computed(() => taskSections(tasks.result, '/diagnosis', tasks.state).filter(block =>
  !['issues', 'findings', 'evidence'].includes(block.key) &&
  !(block.key === 'diagnosis' && typeof block.value === 'object')))
</script>

<template>
  <section class="card result-body">
    <dl v-if="model.data.issues.length" class="overview" aria-label="数据质量概览">
      <div v-for="[label, value] in metrics" :key="label">
        <dt>{{ label }}</dt><dd>{{ value }}</dd>
      </div>
    </dl>
    <div class="tabs" role="group" aria-label="智能诊断">
      <button v-for="(name, i) in ['问题清单', '证据定位', '执行过程', '异常数据']" :key="name" :aria-pressed="tab === i"
        @click="tab = i">{{ name }}</button>
    </div>
    <template v-if="tab === 2">
      <div v-if="tasks.progress && !tasks.busy && !tasks.paused" class="toolbar">
        <button class="inline-link" :disabled="busy" @click="loadHistory">{{ busy ? '正在读取…' : '读取后端时间线' }}</button>
        <span v-if="warning" role="alert" class="note">{{ warning }} 已保留原有进度。</span>
        <span v-else-if="history" role="status" class="note">已载入后端时间线</span>
      </div>
      <ExecutionTimeline :execution="history ?? tasks.progress?.execution" :stage="tasks.progress?.stage"
        :running="tasks.polling && !tasks.paused" />
    </template>
    <template v-else-if="tab === 3">
      <p v-if="tasks.state === 'review'" class="note">任务待复核。原始记录、异常分数和预测标记已隐藏，请查看问题清单中的公开依据。</p>
      <template v-else-if="tasks.result && tasks.state === 'complete' && !tasks.busy && !tasks.paused">
        <IqrSummary v-if="model.iqr.groups.length" :groups="model.iqr.groups" :key="tasks.current?.id" />
        <AnomalyPanel v-if="iqrRows.issues.length" :data="iqrRows" :runs="[]" :total="total" :field-order="fieldOrder" statistical :review-task="reviewTask" />
        <AnomalyPanel :data="model.anomalies" :runs="runs" :total="total" :field-order="fieldOrder" :review-task="reviewTask"
          :separate="!!model.iqr.groups.length" :source="tasks.progress?.source" />
      </template>
      <p v-else class="note">暂时没有可展示的已完成检测结果。</p>
    </template>
    <template v-else-if="!tasks.busy && !tasks.paused && tasks.result">
      <DiagnosticIssues v-if="tasks.state !== 'failed'" :data="model.data" :tab="tab" />
      <TaskResultBlock v-if="model.unmatched.length" title="诊断证据" :value="model.unmatched" diagnostic />
      <template v-if="tab === 0">
        <TaskResultBlock v-for="block in extra" :key="block.key" :title="block.title" :value="block.value" diagnostic />
        <details v-if="tasks.state === 'complete' && !tasks.cards.length" class="spaced">
          <summary>查看任务结果字段</summary>
          <pre>{{ fields.names.join(' · ') }}</pre>
          <p v-if="fields.ids.length" class="note">
            异常记录行标识（最多 20 条） · {{ fields.ids.join('、') }}
            <RouterLink class="inline-link" to="/experiments">查看异常记录</RouterLink>
          </p>
        </details>
      </template>
    </template>
    <p v-else class="note">任务结果暂不可用，可在「执行过程」查看后端已返回的阶段。</p>
  </section>
</template>

<style scoped>
.overview { display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); margin: 0 0 22px; }
.overview div { padding-left: 24px; border-left: 1px solid var(--line); }
.overview div:first-child { padding-left: 0; border-left: 0; }
dt { color: #60718c; font-size: 13px; }
dd { font-size: 25px; margin: 5px 0 0; color: #1e3050; font-weight: 650; }
.tabs { display: flex; flex-wrap: wrap; gap: clamp(16px, 3vw, 40px); border-bottom: 1px solid var(--line); margin-bottom: 19px; }
.tabs button { padding-bottom: 13px; border-bottom: 3px solid transparent; color: #556686; font-size: clamp(13px, 2vw, 15px); }
.tabs button[aria-pressed=true] { border-color: var(--blue); color: var(--blue); font-weight: 600; }
pre { font: 13px/1.75 Consolas, monospace; max-height: 480px; white-space: pre-wrap; overflow: auto; padding: 16px; background: #f6f9fe; border-radius: 10px; }
@media (max-width: 655px) {
  .overview { grid-template-columns: repeat(2, minmax(0,1fr)); gap: 13px; }
  .overview div:nth-child(odd) { padding: 0; border: 0; }
  dd { font-size: 21px; }
}
</style>

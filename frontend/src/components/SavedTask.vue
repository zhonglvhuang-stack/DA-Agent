<script setup lang="ts">
import { computed, ref } from 'vue'
import type { SavedResult } from '../utils/resultHistory'
import type { ReviewTask } from '../utils/manualReview'
import { backendDiagnosis } from '../utils/backendDiagnosis'
import { backendExperiments, backendProfile, backendScores } from '../utils/backendCharts'
import { completionDetails } from '../utils/savedTask'
import { taskSections } from '../utils/taskSections'
import CompletionDetails from './CompletionDetails.vue'
import DiagnosticIssues from './DiagnosticIssues.vue'
import AnomalyPanel from './AnomalyPanel.vue'
import IqrSummary from './IqrSummary.vue'
import TaskResultBlock from './TaskResultBlock.vue'
import RowPlot from './RowPlot.vue'
import ScoreCharts from './ScoreCharts.vue'

// Only read the selected record. Never consult the current file preview,
// run a job, or use the current task's report links for historical data.
const props = defineProps<{ record: Extract<SavedResult, { kind: 'remote' }>, reviewTask?: ReviewTask }>()
const body = props.record.body
const profile = computed(() => backendProfile(body))
const diagnosis = computed(() => backendDiagnosis(body, false))
const runs = computed(() => backendExperiments(body))
const details = computed(() => completionDetails(body, props.record.target.datasetId))
const scores = computed(() => backendScores(body, props.record.truth))
const fields = computed(() => profile.value.fields.map(field => field.name))
const iqrRows = computed(() => ({ ...diagnosis.value.data, issues: diagnosis.value.iqr.located }))
const extra = computed(() => taskSections(body, '/diagnosis', 'complete')
  .filter(block => !['issues', 'findings', 'evidence', 'diagnosis'].includes(block.key)))
const tabs = computed(() => {
  const names: string[] = []
  if (details.value || runs.value.fills.length || props.record.mode === 'controlled') names.push('缺失补全')
  if (runs.value.detectors.length || diagnosis.value.iqr.groups.length || iqrRows.value.issues.length ||
    props.record.mode === 'anomaly') names.push('异常检测')
  if (diagnosis.value.data.issues.length || extra.value.length) names.push('诊断结果')
  if (scores.value.length) names.push('评测指标')
  names.push('结果数据')
  return names
})
const tab = ref(tabs.value[0])
const blocks = computed(() => ['/profile', '/experiments', '/evaluation', '/reports']
  .flatMap(path => taskSections(body, path, 'complete')))
</script>

<template>
  <div class="result-body">
    <div class="tabs" role="group" aria-label="历史结果分类">
      <button v-for="name in tabs" :key="name" :aria-pressed="tab === name" @click="tab = name">{{ name }}</button>
    </div>
    <template v-if="tab === '缺失补全'">
      <CompletionDetails v-if="details" :details="details" />
      <p v-if="record.mode === 'controlled'" class="note">遮蔽评测包含人工隐藏的位置。下方显示实验返回的预测结果。</p>
      <RowPlot v-if="runs.fills.length" :runs="runs.fills" />
      <template v-else-if="!details">
        <TaskResultBlock v-for="block in blocks.filter(item => item.key.startsWith('prediction'))" :key="block.key"
          :title="block.title" :value="block.value" :diagnostic="false" />
        <p v-if="!blocks.some(item => item.key.startsWith('prediction'))" class="note">未返回逐格预测，可查看评测指标或结果数据。</p>
      </template>
    </template>
    <template v-else-if="tab === '异常检测'">
      <IqrSummary v-if="diagnosis.iqr.groups.length" :groups="diagnosis.iqr.groups" />
      <AnomalyPanel v-if="iqrRows.issues.length" :data="iqrRows" :runs="[]" :total="profile.total" :field-order="fields" statistical :review-task="reviewTask" />
      <AnomalyPanel :data="diagnosis.anomalies" :runs="runs.detectors" :total="profile.total" :review-task="reviewTask"
        :field-order="fields" :separate="!!diagnosis.iqr.groups.length" />
    </template>
    <template v-else-if="tab === '诊断结果'">
      <DiagnosticIssues :data="diagnosis.data" :tab="0" />
      <TaskResultBlock v-for="block in extra" :key="block.key" :title="block.title" :value="block.value" diagnostic />
    </template>
    <template v-else-if="tab === '评测指标'">
      <ScoreCharts v-if="scores.some(group => !group.benchmark)" :groups="scores.filter(group => !group.benchmark)" />
      <ScoreCharts v-if="scores.some(group => group.benchmark)" :groups="scores.filter(group => group.benchmark)" benchmark />
    </template>
    <template v-else>
      <TaskResultBlock v-for="block in blocks" :key="block.key" :title="block.title" :value="block.value" :diagnostic="false" />
      <details><summary>查看已保存的 JSON 数据</summary><pre>{{ JSON.stringify(body, null, 2) }}</pre></details>
    </template>
  </div>
</template>

<style scoped>
.tabs { display: flex; flex-wrap: wrap; gap: 6px 18px; border-bottom: 1px solid var(--line); margin-bottom: 16px; }
.tabs button { color: #546580; padding: 10px 0; border-bottom: 3px solid transparent; }
.tabs button[aria-pressed=true] { color: var(--blue); border-color: currentColor; font-weight: 600; }
details { margin: 15px 0; color: #435877; }
pre { white-space: pre-wrap; max-height: 48vh; overflow: auto; }
</style>

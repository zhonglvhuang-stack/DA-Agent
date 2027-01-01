<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowLeft, ClipboardList, RefreshCw } from '@lucide/vue'
import { states } from '../api/tasks'
import { useTasks } from '../stores/tasks'
import { taskSections } from '../utils/taskSections'
import { taskLayers } from '../utils/taskResults'
import { splitDetection } from '../utils/reviewCounts'
import { backendProfile, backendExperiments, backendScores } from '../utils/backendCharts'
import { backendDiagnosis } from '../utils/backendDiagnosis'
import PageHeading from '../components/PageHeading.vue'
import ResultHistory from '../components/ResultHistory.vue'
import SaveStatus from '../components/SaveStatus.vue'
import TaskReport from '../components/TaskReport.vue'
import StreamFeed from '../components/StreamFeed.vue'
import TaskResultBlock from '../components/TaskResultBlock.vue'
import BackendDiagnosis from './BackendDiagnosis.vue'
import SingleExperiment from '../components/SingleExperiment.vue'
import GovernanceSummary from '../components/GovernanceSummary.vue'
import DcaReview from '../components/DcaReview.vue'
import CompletionDetails from '../components/CompletionDetails.vue'
import { useTaskFlow } from '../utils/taskFlow'
import { useCatalog } from '../stores/catalog'
import type { sections } from '../router'

const props = defineProps<{ section: typeof sections[number] }>()
const tasks = useTasks()
const stages = useTaskFlow()
const catalog = useCatalog()
const BenchmarkView = defineAsyncComponent(() => import('./BenchmarkView.vue'))
const benchmark = ref(useRoute().query.tab === 'benchmark' && props.section.path === '/evaluation')
const BackendCharts = defineAsyncComponent(() => import('./BackendCharts.vue'))
const charts = computed(() => {
  const body = tasks.result
  if (!body || tasks.state !== 'complete' || tasks.busy || tasks.paused) return
  if (props.section.path === '/profile') {
    const profile = backendProfile(body)
    if (profile.fields.length || profile.issues.length) return { profile }
  }
  if (props.section.path === '/experiments') {
    const runs = backendExperiments(body)
    if (runs.fills.length || runs.detectors.length) return { experiments: { ...runs, diagnosis: backendDiagnosis(body, false).data } }
  }
  if (props.section.path === '/evaluation') {
    const groups = backendScores(body, tasks.progress?.truth)
    if (groups.length) return { groups }
  }
})
const blocks = computed(() => taskSections(tasks.result, props.section.path, tasks.state)
  .filter(block => !(block.key === 'prediction' && tasks.completion?.error)))
const evaluationNote = computed(() => {
  if (props.section.path !== '/evaluation' || tasks.state !== 'complete' || !tasks.result) return ''
  const layers = taskLayers(tasks.result)
  if (layers.some(v => v.mode === 'real_completion')) return '真实缺失位置没有对照真值，无法计算补全误差。可在上传工作台另选遮蔽评测。'
  if (!tasks.progress?.truth && !tasks.hiddenMetrics && layers.some(v => (v.source === 'D' || splitDetection(v)) && v.verified === true)) {
    return '本次检测没有可核实的真实标签。可在算法实验查看异常分数和标记。'
  }
  return ''
})
const hasAnomalies = computed(() => tasks.state === 'complete' && tasks.result &&
  (taskLayers(tasks.result).some(splitDetection) || taskSections(tasks.result, '/experiments', tasks.state)
    .some(block => block.key === 'anomaly' || block.key === 'anomalies')))
</script>

<template>
  <PageHeading :title="section.title" :description="section.path === '/evaluation'
    ? '查看当前任务的算法指标，或独立对比智能体评测批次。' : '仅展示当前后端任务返回的内容。'">
    <ResultHistory :archive="tasks.archive" />
  </PageHeading>
  <SingleExperiment v-if="section.path === '/experiments'" :key="catalog.caseId" />
  <section class="card">
    <div v-if="section.path === '/evaluation'" class="evaluation-tabs" role="group" aria-label="实验评测">
      <button :aria-pressed="!benchmark" @click="benchmark = false">当前任务评测</button>
      <button :aria-pressed="benchmark" @click="benchmark = true">智能体基准评测</button>
    </div>
    <BenchmarkView v-if="benchmark" />
    <template v-else>
    <div class="line between">
      <h2><ClipboardList :size="20" />当前任务</h2>
      <RouterLink to="/" class="link"><ArrowLeft :size="15" />返回工作台</RouterLink>
    </div>
    <div v-if="!tasks.current" class="feedback">
      <p>尚未选择后端任务。请在工作台提交任务，或输入已有的任务编号。</p>
      <RouterLink to="/" class="primary">前往工作台</RouterLink>
    </div>
    <template v-else>
      <div class="line spaced">
        <span v-if="tasks.state" class="badge" :class="{ ok: tasks.state === 'complete', warn: tasks.state === 'review', bad: tasks.state === 'failed' }">
          {{ states[tasks.state] }}
        </span>
        <b>{{ tasks.current.title }}</b>
        <span class="muted">编号 <span class="mono">{{ tasks.current.id }}</span></span>
        <SaveStatus :archive="tasks.archive" :id="tasks.state === 'complete' ? tasks.current.id : undefined" />
        <RouterLink v-if="tasks.completion && section.path !== '/experiments'" class="link" to="/experiments">查看补全明细</RouterLink>
        <button class="link" :disabled="tasks.busy" @click="tasks.recover(tasks.current.id)">
          <RefreshCw :size="14" />{{ tasks.paused ? '继续查询' : '重新查询' }}
        </button>
      </div>
      <p v-if="tasks.progress?.message" class="muted spaced">{{ tasks.progress.message }}</p>
      <DcaReview :key="tasks.current.id" />
      <CompletionDetails v-if="section.path === '/experiments' && tasks.completion" :details="tasks.completion" />
      <p v-if="tasks.error" role="alert" class="message bad">{{ tasks.error }}</p>
      <p v-if="tasks.polling" role="status" class="message">正在查询任务状态和结果…</p>
      <p v-else-if="tasks.paused" class="message">查询已暂停，后端任务没有被取消。</p>
      <p v-if="tasks.state === 'review'" class="message warn">
        结果待复核。请核对问题和证据，验证通过前不展示处理结果和评测指标。
        <RouterLink v-if="section.path !== '/diagnosis'" class="link" to="/diagnosis">查看诊断证据</RouterLink>
      </p>
      <p v-else-if="tasks.state === 'failed'" class="message bad">任务未成功，不能将未验证的输出作为治理结果。</p>
      <template v-if="section.path !== '/diagnosis' && !tasks.busy && !tasks.paused">
        <p v-if="tasks.hiddenMetrics && section.path === '/evaluation'" class="message warn">
          未确认异常检测所需的真值标签，已隐藏依赖标签的效果指标。请根据异常分数和原始记录复核。
          <RouterLink v-if="hasAnomalies" class="link" to="/experiments">查看异常记录</RouterLink>
        </p>
        <p v-if="evaluationNote" class="message">{{ evaluationNote }}</p>
        <GovernanceSummary v-if="section.path === '/reports' && tasks.state === 'complete' && tasks.result" :steps="stages" />
        <StreamFeed v-if="section.path === '/reports' && tasks.reportCard && tasks.canReport"
          :key="tasks.current.id" only-report />
        <TaskReport v-else-if="section.path === '/reports' && tasks.canReport"
          :mode="tasks.progress?.mode" :controlled="tasks.progress?.controlled"
          :key="tasks.current.id" :id="tasks.current.id" :case-id="tasks.current.caseId"
          :dataset-id="tasks.current.datasetId" :sheet-index="tasks.current.sheetIndex" :downloads="tasks.downloads"
          :review="tasks.state === 'review'" :truth="tasks.progress?.truth" />
        <p v-else-if="section.path === '/reports' && tasks.state === 'complete'" class="message">本次任务没有提供可下载的报告。</p>
        <BackendCharts v-if="charts" :key="tasks.current.id" v-bind="charts" />
        <p v-if="!tasks.completion && blocks.some(block => block.key === 'prediction') && !charts?.experiments?.fills.length" class="message">
          已返回补全预测值。缺少可对齐的原始数据或行标识，暂时无法绘制补全前后热力图。
        </p>
        <TaskResultBlock v-for="block in blocks" :key="tasks.current.id + block.key" :value="block.value"
          :title="block.title" :profile="block.key === 'profile' || block.key === 'data_profile'" :diagnostic="false" />
        <p v-if="tasks.result && !charts && !blocks.length && !evaluationNote && tasks.state === 'complete' && section.path !== '/reports'
          && !(section.path === '/experiments' && tasks.completion)
          && !(tasks.hiddenMetrics && section.path === '/evaluation')" class="message">
          本次结果中没有可识别的「{{ section.title }}」数据。
          <RouterLink to="/reports">查看后端报告</RouterLink>
        </p>
      </template>
    </template>
    </template>
  </section>
  <BackendDiagnosis v-if="tasks.current && section.path === '/diagnosis'" :key="tasks.current.id" />
</template>

<style scoped>
.evaluation-tabs { display: flex; gap: clamp(14px, 3vw, 40px); border-bottom: 1px solid var(--line); margin-bottom: 21px; }
.evaluation-tabs button { padding-bottom: 15px; border-bottom: 3px solid transparent; color: #546580; font-size: clamp(13px, 2vw, 15px); }
.evaluation-tabs button[aria-pressed=true] { border-color: var(--blue); color: var(--blue); font-weight: 600; }
</style>

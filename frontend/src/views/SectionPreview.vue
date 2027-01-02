<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowLeft, Database, Rows3, Copy, CircleDashed, ScanSearch } from '@lucide/vue'
import type { sections } from '../router'
import PageHeading from '../components/PageHeading.vue'
import ResultHistory from '../components/ResultHistory.vue'
import { useWorkbench } from '../stores/workbench'
import { percent } from '../utils/numbers'
import ProfileView from './ProfileView.vue'
import DiagnosisView from './DiagnosisView.vue'
import ExperimentsView from './ExperimentsView.vue'
import EvaluationView from './EvaluationView.vue'
import ReportView from './ReportView.vue'

const props = defineProps<{ section: typeof sections[number] }>()
const store = useWorkbench()
const route = useRoute()
const TeamDiagnosis = import.meta.env.MODE === 'offline' ? null : defineAsyncComponent(() => import('./TeamDiagnosis.vue'))
const handoff = computed(() => route.query.source === 'b' && ['/profile', '/diagnosis'].includes(route.path))
const tab = ref(0)
const BenchmarkView = defineAsyncComponent(() => import('./BenchmarkView.vue'))
const benchmark = computed(() => props.section.path === '/evaluation' && tab.value === 2)
if (props.section.path === '/evaluation' && route.query.tab === 'benchmark') tab.value = 2
const result = computed(() => store.result)
const reviewTask = computed(() => store.archiveId ? {
  id: store.archiveId, target: { caseId: store.caseId }, archive: store.archive,
} : undefined)
if (props.section.path === '/diagnosis' && route.query.tab === 'anomalies') tab.value = 3
const issuesRequested = route.query.row && route.query.sample === store.caseId
if (props.section.path === '/diagnosis' && issuesRequested) tab.value = 1
if (props.section.path === '/experiments' && route.query.tab === '1') tab.value = 1

watch([() => store.caseId, handoff], () => { if (!TeamDiagnosis || !handoff.value) void store.loadResult() }, { immediate: true })

const metrics = computed(() => {
  const data = result.value
  if (!data) return []
  return [
    { icon: Rows3, label: '数据行数', value: data.table.rows.length, unit: '行' },
    { icon: CircleDashed, label: data.table.valueLabel + '缺失率', value: percent(data.missing.length / data.table.rows.length) },
    { icon: Copy, label: '重复标识', value: data.duplicates, unit: '项' },
    { icon: ScanSearch, label: '疑似异常', value: data.detectors[1].indices.length, unit: '项' },
  ]
})
</script>

<template>
  <TeamDiagnosis v-if="TeamDiagnosis && handoff" />
  <template v-else>
  <PageHeading :title="section.title" :description="section.description">
    <ResultHistory :archive="store.archive" sample />
  </PageHeading>
  <section v-if="!benchmark" class="card overview" aria-label="当前案例">
    <div class="card-heading">
      <div class="context">
        <Database :size="18" />
        <strong>{{ store.dataset }}</strong><span>{{ result?.input ? '自动预演' : '合成样例' }}</span>
      </div>
      <RouterLink to="/" class="text-action"><ArrowLeft :size="16" />返回工作台</RouterLink>
    </div>
    <dl v-if="result">
      <div v-for="metric in metrics" :key="metric.label">
        <dt><component :is="metric.icon" :size="16" />{{ metric.label }}</dt>
        <dd>{{ metric.value }} <small>{{ metric.unit }}</small></dd>
      </div>
    </dl>
  </section>
  <section class="card">
    <div class="switcher" role="group" :aria-label="section.title">
      <button v-for="(name, i) in section.tabs" :key="name" :aria-pressed="tab === i" @click="tab = i">{{ name }}</button>
    </div>
    <h2 v-if="!benchmark" class="sr-only">{{ section.tabs[tab] }}</h2>
    <BenchmarkView v-if="benchmark" />
    <div v-else-if="store.busy" class="feedback" role="status">正在自动预演，请稍候…</div>
    <div v-else-if="store.error" class="feedback" role="alert">
      <p>{{ store.error }}</p>
      <button class="secondary" @click="store.loadResult(store.progress === 'failed')">重试</button>
    </div>
    <div v-else-if="result" :key="store.resultId" class="result-body">
      <ProfileView v-if="section.path === '/profile'" :tab="tab" :result="result" />
      <DiagnosisView v-else-if="section.path === '/diagnosis'" :tab="tab" :result="result" :review-task="reviewTask" />
      <ExperimentsView v-else-if="section.path === '/experiments'" :tab="tab" :result="result" />
      <EvaluationView v-else-if="section.path === '/evaluation'" :tab="tab" :result="result" />
      <ReportView v-else :tab="tab" :result="result" :result-id="store.resultId" />
    </div>
    <div v-else class="feedback" role="status">正在读取本地示例…</div>
  </section>
  </template>
</template>

<style scoped>
.overview { padding-block: 21px; }
.context { display: flex; align-items: center; gap: 9px; font-size: 16px; flex-wrap: wrap; }
.context svg { color: var(--blue); }
.context span { color: #3466d2; background: #eef4ff; font-size: 12px; padding: 3px 8px; border-radius: 6px; }
.text-action { flex-shrink: 0; }
dl { display: grid; grid-template-columns: repeat(4, 1fr); margin: 18px 0 0; padding-top: 18px; border-top: 1px solid var(--line); }
dl div { padding-inline: clamp(12px, 2.8vw, 44px) 8px; border-left: 1px solid var(--line); }
dl div:first-child { border: 0; padding-left: 0; }
dt { display: flex; align-items: center; gap: 7px; color: #657590; font-size: 13px; }
dt svg { color: #4876de; }
dl div:nth-child(2) svg { color: #ea913e; }
dl div:nth-child(3) svg { color: #8455eb; }
dl div:last-child svg { color: #e0655b; }
dd { margin: 7px 0 0; font-size: 26px; line-height: 1.2; font-weight: 650; font-variant-numeric: tabular-nums; }
small { font-size: 13px; font-weight: 400; color: #657590; }
.switcher { display: flex; gap: clamp(14px, 3vw, 40px); border-bottom: 1px solid var(--line); margin-bottom: 21px; }
.switcher button { padding: 0 0 15px; border-bottom: 3px solid transparent; color: #546580; font-size: clamp(13px, 2vw, 15px); }
.switcher button[aria-pressed=true] { border-color: var(--blue); color: var(--blue); font-weight: 600; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
@media (max-width: 1050px) { dl div { padding-left: 13px; } }
@media (max-width: 760px) {
  dl { grid-template-columns: repeat(2, 1fr); gap: 16px 0; }
  dl div:nth-child(odd) { border-left: 0; padding-left: 0; }
  dt { font-size: 12px; gap: 5px; }
  dd { font-size: 22px; }
  .context { font-size: 14px; gap: 6px; }
  .text-action { font-size: 12px; }
  .switcher { margin-bottom: 16px; }
  .overview { padding-block: 16px; }
}
</style>

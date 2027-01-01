<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ChevronLeft, ChevronRight, FileSearch, X } from '@lucide/vue'
import type { Diagnosis } from '../types/diagnosis'
import { indexRecords, issueTitle, unique } from '../utils/diagnosis'
import { lineLabel } from '../utils/datasetFormat'
import EvidenceDetail from './EvidenceDetail.vue'

const props = defineProps<{ data: Diagnosis, tab: number, initialRow?: string }>()
const kind = ref('')
const route = useRoute()
const severity = ref('')
const page = ref(0)
const pageSize = 10
const drawer = ref<HTMLDialogElement>()
const expanded = ref(false)
let opener: HTMLElement | undefined
const active = ref(0)
const issues = computed(() => props.data.issues)
const index = computed(() => indexRecords(props.data))
const selected = computed(() => issues.value[active.value])
const kinds = computed(() => unique(issues.value.map(item => item.kind)))
const levels = computed(() => unique(issues.value.map(item => item.severity)))
const filtered = computed(() => issues.value.map((issue, i) => ({ issue, i }))
  .filter(({ issue }) => (!kind.value || issue.kind === kind.value) && (!severity.value || issue.severity === severity.value)))
const visible = computed(() => filtered.value.slice(page.value * pageSize, (page.value + 1) * pageSize))
const choices = computed(() => props.tab === 1 ? issues.value.map((_, i) => i) : filtered.value.map(row => row.i))
const position = computed(() => choices.value.indexOf(active.value))

watch([kind, severity], () => { page.value = 0 })
watch(() => props.data, data => {
  drawer.value?.close()
  const requested = route.query.kind
  kind.value = typeof requested === 'string' && data.issues.some(item => item.kind === requested) ? requested : ''
  severity.value = ''
  page.value = 0
  active.value = Math.max(0, data.issues.findIndex(item => item.locations[0].ids[0] === props.initialRow))
}, { immediate: true })
function move(offset: number) {
  active.value = choices.value[position.value + offset]
  if (drawer.value) drawer.value.scrollTop = 0
}
async function open(i: number, event: MouseEvent) {
  opener = event.currentTarget as HTMLElement
  active.value = i
  await nextTick()
  drawer.value?.showModal()
  expanded.value = true
  if (drawer.value) drawer.value.scrollTop = 0
}
async function closed() {
  expanded.value = false
  await nextTick()
  opener?.focus({ preventScroll: true })
  opener = undefined
}
</script>

<template>
  <div class="diagnostics">
    <p v-if="!issues.length" class="note">{{ data.sample ? '样例中没有需要复查的记录。' : '当前任务未返回可展示的问题清单。' }}</p>
    <template v-else-if="tab === 1 && selected">
      <div class="toolbar">
        <h3>{{ issueTitle(selected, data.sample) }}</h3>
        <select v-model="active" class="filter" aria-label="选择证据">
          <option v-for="(opt, i) in issues" :key="i" :value="i">{{ i + 1 }} · {{ issueTitle(opt, data.sample) }}</option>
        </select>
      </div>
      <EvidenceDetail :key="active" :issue="selected" :index="index" :review="data.review" :sample="data.sample"
        :task-recommendation="data.taskRecommendation" />
    </template>
    <div v-else :aria-hidden="expanded || undefined">
      <div class="toolbar">
        <span class="total" aria-live="polite"><b>{{ filtered.length }}</b> / {{ issues.length }} 项问题</span>
        <div class="filters">
          <select v-model="kind" class="filter" aria-label="筛选问题类型">
            <option value="">全部问题</option><option v-for="item in kinds" :key="item">{{ item }}</option>
          </select>
          <select v-model="severity" class="filter" aria-label="筛选严重程度">
            <option value="">全部严重程度</option><option v-for="item in levels" :key="item">{{ item }}</option>
          </select>
          <button v-if="kind || severity" class="inline-link" @click="kind = severity = ''">清除筛选</button>
        </div>
      </div>
      <div class="table-wrap">
        <table aria-label="问题清单" class="stack-table findings">
          <thead><tr><th>问题类型</th><th>严重程度</th><th>涉及字段与来源</th><th>证据摘要</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="{ issue, i } in visible" :key="i">
              <td><span class="label-chip" :data-kind="issue.kind">{{ issue.kind }}</span><span v-if="issue.id" class="sub">{{ issue.id }}</span></td>
              <td><span class="severity" :data-level="issue.severity">{{ issue.severity }}</span></td>
              <td>
                {{ unique(issue.locations.flatMap(item => item.fields)).join('、') || '—' }}
                <span class="sub">{{ unique(issue.locations.map(item => item.file)).join('、') }}</span>
              </td>
              <td>
                <div class="summary">{{ unique([issue.title, ...issue.locations[0].basis]).join(' · ') || '未提供判定依据' }}</div>
                <span v-if="issue.locations[0].ids.length" class="sub">
                  {{ data.sample ? '样例行号' : '原行标识' }} {{ issue.locations[0].ids.slice(0, 5).join('、') }}{{ issue.locations[0].ids.length > 5 ? '…' : '' }}
                </span>
                <span v-if="issue.locations[0].lines.length" class="sub">{{ lineLabel(issue.locations[0].file) }} {{ issue.locations[0].lines.slice(0, 10).join('、') }}{{ issue.locations[0].lines.length > 10 ? '…' : '' }}</span>
                <span v-if="issue.locations.length > 1" class="sub">共 {{ issue.locations.length }} 处证据</span>
              </td>
              <td><button class="inline-link inspect" aria-haspopup="dialog" @click="open(i, $event)"><FileSearch :size="15" />查看证据</button></td>
            </tr>
            <tr v-if="!visible.length"><td colspan="5">没有符合条件的问题。</td></tr>
          </tbody>
        </table>
      </div>
      <div v-if="filtered.length > pageSize" class="pager">
        <span>第 {{ page + 1 }} / {{ Math.ceil(filtered.length / pageSize) }} 页</span>
        <div>
          <button class="icon-button" :disabled="!page" aria-label="上一页" @click="page--"><ChevronLeft :size="16" /></button>
          <button class="icon-button" :disabled="(page + 1) * pageSize >= filtered.length" aria-label="下一页" @click="page++"><ChevronRight :size="16" /></button>
        </div>
      </div>
      <p v-if="data.sample" class="note hint">示例分级按复核优先级设置。疑似异常为高，重复标识为中，缺失值为低。</p>
    </div>
    <dialog v-if="tab === 0 && selected" ref="drawer" class="evidence-drawer" aria-labelledby="evidence-title"
      @close="closed" @click.self="drawer?.close()">
      <div class="sheet">
        <header>
          <div class="navigator">
            <span>证据详情 · {{ position + 1 }} / {{ choices.length }}</span>
            <button class="icon-button" aria-label="上一条证据" :disabled="position <= 0" @click="move(-1)"><ChevronLeft :size="18" /></button>
            <button class="icon-button" aria-label="下一条证据" :disabled="position >= choices.length - 1" @click="move(1)"><ChevronRight :size="18" /></button>
            <button class="icon-button" autofocus aria-label="关闭证据详情" @click="drawer?.close()"><X :size="19" /></button>
          </div>
          <h2 id="evidence-title" aria-live="polite">{{ issueTitle(selected, data.sample) }}</h2>
        </header>
        <EvidenceDetail v-if="expanded" :key="active" :issue="selected" :index="index" :review="data.review" :sample="data.sample"
          :task-recommendation="data.taskRecommendation" />
      </div>
    </dialog>
  </div>
</template>

<style scoped>
.diagnostics { min-width: 0; overflow-wrap: anywhere; }
.total { font-size: 13px; color: #536586; }
.total b { font-size: 19px; color: #1c3156; }
.filters, .navigator, .inspect { display: flex; align-items: center; gap: 8px; }
.filters { flex-wrap: wrap; max-width: 100%; }
.filter { max-width: 100%; min-width: 0; }
.filters .filter { max-width: 220px; padding-right: 10px; }
.filters .filter:last-of-type { min-width: 146px; }
.inspect { color: var(--blue); gap: 5px; white-space: nowrap; }
.findings { table-layout: fixed; }
.findings th:nth-child(1) { width: 15%; }
.findings th:nth-child(2) { width: 13%; }
.findings th:nth-child(3) { width: 22%; }
.findings th:last-child { width: 113px; }
.findings tbody td { white-space: normal; }
.findings .label-chip[data-kind='重复记录'] { color: #7446bc; background: #f3edff; }
.findings .label-chip[data-kind='异常数值'] { color: #ba4036; background: #ffedec; }
.sub { display: block; margin-top: 4px; font-size: 12px; color: #61718a; }
.summary { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }
.severity { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: #657590; }
.severity::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: currentColor; flex: none; }
.severity:is([data-level=高], [data-level=严重]) { color: #c03640; }
.severity[data-level=中] { color: #a05a09; }
.severity[data-level=低] { color: #067a64; }
.diagnostics .hint { margin-top: 12px; padding: 0; }
.diagnostics dialog.evidence-drawer { padding: 0; margin: 0 0 0 auto; width: min(610px, 100vw); height: 100dvh;
  max-width: 100vw; max-height: 100dvh; border: 0; border-radius: 18px 0 0 18px; color: inherit;
  overscroll-behavior: contain; box-shadow: -10px 0 46px #13294d1a; }
.evidence-drawer::backdrop { background: #11254468; }
.sheet { min-height: 100%; padding: 0 26px 30px; }
header { position: sticky; top: 0; background: white; padding: 16px 0; margin-bottom: 16px; border-bottom: 1px solid var(--line); z-index: 1; }
.navigator { margin-bottom: 9px; gap: 4px; }
.navigator span { margin-right: auto; color: var(--blue); font-weight: 550; }
@media (max-width: 820px) {
  .filters { width: 100%; }
  .filters .filter, .filters .filter:last-of-type { flex: 1 1 116px; min-width: 0; padding-right: 5px; }
  .filters .inline-link { flex-basis: 100%; text-align: left; }
}
@media (max-width: 655px) {
  .diagnostics .findings tbody td:nth-child(3), .diagnostics .findings tbody td:nth-child(4) { grid-column: 1 / -1; text-align: left; }
  .diagnostics .findings tbody td:last-child { grid-column: 1 / -1; justify-self: end; }
  .diagnostics .inspect { display: flex; }
  .diagnostics dialog.evidence-drawer { border-radius: 0; }
  .sheet { padding: 0 16px 24px; }
}
</style>

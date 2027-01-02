<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { ChevronLeft, ChevronRight, X } from '@lucide/vue'
import type { DetectorRun } from '../types/charts'
import type { Diagnosis } from '../types/diagnosis'
import { anomalyData, type AlertRow } from '../utils/anomalies'
import { createContext } from '../utils/anomalyContext'
import { unique } from '../utils/diagnosis'
import { percent } from '../utils/numbers'
import { jsonDataset } from '../utils/datasetFormat'
import { decisions, reviewable, reviewBucket, type ReviewFilter, type ReviewTask } from '../utils/manualReview'
import { useManualReview, type ReviewChange } from '../utils/useManualReview'
import AnomalyCharts from './AnomalyCharts.vue'
import AnomalyDetail from './AnomalyDetail.vue'
import EvidenceDetail from './EvidenceDetail.vue'
import ManualReview from './ManualReview.vue'
import ReviewProgress from './ReviewProgress.vue'

const props = defineProps<{
  data: Diagnosis, runs: DetectorRun[], total?: number, range?: string
  statistical?: boolean, separate?: boolean, source?: string, fieldOrder?: string[]
  reviewTask?: ReviewTask
}>()
const method = ref(0)
const run = computed(() => props.runs[method.value])
const checks = computed(() => run.value?.checks)
const split = computed(() => checks.value?.split)
const model = computed(() => anomalyData(props.data, run.value))
const records = computed(() => model.value.rows)
const contextFor = computed(() => createContext(props.data, records.value, run.value, props.total))
const alerts = computed(() => records.value.filter(row => row.types.length))
const reviewScope = computed(() => {
  const task = props.reviewTask
  if (!task || props.data.review || checks.value === null) return
  const panel = props.statistical ? 'IQR' : props.data.sample ? '样例' : run.value ? '算法检测' : '诊断证据'
  return {
    task, bucket: reviewBucket(task.target, panel, method.value, run.value?.method, run.value?.field),
    method: [panel, run.value?.method, run.value?.field].filter(Boolean).join(' · '),
  }
})
const { counts, saved, loading, saving, error: reviewError, load, change, download } = useManualReview(reviewScope, alerts)
const reviewFilter = ref<ReviewFilter>('')
const editor = ref<InstanceType<typeof ManualReview>>()
const canReview = computed(() => counts.value.total > 0 && !reviewError.value)
function resultOf(row: AlertRow) {
  return reviewable(row) ? saved.value.get(row.key)?.decision ?? 'pending' : undefined
}
function manualLabel(row: AlertRow) {
  const result = resultOf(row)
  return result === 'pending' ? '未复核' : result ? decisions[result] : '—'
}
const title = computed(() => props.statistical ? 'IQR 记录定位'
  : props.data.sample ? '异常记录分析'
  : run.value ? '算法检测结果'
  : records.value.length || model.value.groups.length ? '诊断证据'
  : props.separate ? '算法检测结果' : '异常记录分析')
const fields = computed(() => unique(alerts.value.flatMap(row => row.fields.concat(row.missingFields ?? []))))
const kinds = computed(() => unique(alerts.value.flatMap(row => row.types)))
const complete = computed(() => props.total && records.value.length === props.total && !model.value.conflicts &&
  !model.value.groups.length && unique(records.value.map(r => r.file)).length <= 1 &&
  records.value.every(r => !r.line && (props.data.sample || r.flagged != null)))
const q = ref(''), kind = ref(''), field = ref(''), sort = ref('desc')
const scope = ref('alerts')
const selected = shallowRef<AlertRow>()
const dialog = ref<HTMLDialogElement>()
const page = ref(1), size = 10
const filtered = computed(() => {
  const term = q.value.trim().toLowerCase()
  const rows = (['all','unflagged'].includes(scope.value) ? records.value : alerts.value).filter(r =>
    (!term || r.id.toLowerCase().includes(term) || r.file.toLowerCase().includes(term)) &&
    (!kind.value || r.types.includes(kind.value)) && (!field.value || r.fields.includes(field.value) ||
      (scope.value !== 'detected' && r.missingFields?.includes(field.value))) &&
    (scope.value !== 'detected' || r.priority) &&
    (scope.value !== 'review' || r.review) && (scope.value !== 'high' || r.priority === 'high') &&
    (scope.value !== 'missing' || !!r.missingFields?.length) &&
    (scope.value !== 'onlyMissing' || (!r.priority && !!r.missingFields?.length)) &&
    (scope.value !== 'unflagged' || !r.types.length) &&
    (!reviewFilter.value || reviewFilter.value === resultOf(r)) &&
    (scope.value !== 'ordinary' || r.priority === 'review'))
  if (sort.value !== 'original') rows.sort((a,b) => {
    if (a.score == null || b.score == null) return Number(a.score == null)-Number(b.score == null)
    return (a.score-b.score) * (sort.value === 'desc' ? -1 : 1)
  })
  return rows
})
const pages = computed(() => Math.max(1,Math.ceil(filtered.value.length/size)))
const visible = computed(() => filtered.value.slice((page.value-1)*size,page.value*size))
const position = computed(() => selected.value ? filtered.value.indexOf(selected.value) : -1)
const nextPending = computed(() => {
  if (position.value < 0) return
  const rows = filtered.value
  for (let i = 1; i < rows.length; i++) {
    const row = rows[(position.value + i) % rows.length]
    if (resultOf(row) === 'pending') return row
  }
})
async function saveReview(edit: ReviewChange) {
  const row = selected.value
  if (!row) return '请重新选择记录。'
  // The current row may disappear from the filtered list after the write.
  const next = edit.advance ? nextPending.value : undefined
  const error = await change(row, edit)
  if (!error && next && selected.value === row && filtered.value.includes(next)) await open(next)
  return error
}
const content = ref<HTMLElement>()
const label = (r: AlertRow) => r.priority === 'high' ? (split.value ? '预测异常' : '优先核查')
  : r.priority === 'review' ? (split.value ? '普通复核' : '普通核查') : r.missingFields?.length ? '仅缺失'
  : r.review ? '待核查' : r.types.length ? '疑似异常' : r.flagged === false ? '未标记' : '未提供判定'
const rowName = (r: AlertRow) => (r.line ? (jsonDataset(r.file) ? '逻辑行号 ' : '源文件行 ') : props.data.sample ? '样例行 ' : 'row_id ') + r.id
function reset() {
  q.value = field.value = kind.value = ''
  reviewFilter.value = ''
  sort.value = 'desc'
  scope.value = split.value && checks.value?.high ? 'high' : alerts.value.length ? 'alerts' : 'all'
  page.value = 1
}
watch(() => props.data, () => { method.value = 0 })
watch(model, () => { dialog.value?.close(); selected.value = undefined; reset() }, { immediate:true })
watch([scope,kind,field,q,sort,reviewFilter], () => { page.value = 1 }, { flush:'sync' })
watch(pages, count => { page.value = Math.min(page.value, count) })
watch(reviewError, error => { if (error) reviewFilter.value = '' })
async function open(row: AlertRow, fromChart = false) {
  selected.value = row
  const navigating = dialog.value?.open
  const focused = document.activeElement
  // The scatter plot also contains rows outside the filters. Inspect those
  // in isolation without changing the user's search, scope or ordering.
  if (position.value >= 0) page.value = 1 + Math.floor(position.value / size)
  await nextTick()
  if (selected.value !== row) return
  if (content.value) content.value.scrollTop = 0
  if (fromChart || navigating) dialog.value?.parentElement?.querySelector('tr.active')?.scrollIntoView({ block:'nearest' })
  if (!navigating) dialog.value?.showModal()
  // Switching evidence replaces its controls. The navigation button also
  // becomes disabled at either end. Keep arrow keys inside the open dialog.
  else if (!focused?.isConnected || focused.matches(':disabled') || !dialog.value?.contains(document.activeElement)) {
    content.value?.focus({ preventScroll: true })
  }
}
function step(offset: number) {
  if (position.value < 0) return
  const row = filtered.value[position.value + offset]
  if (row && editor.value?.mayLeave() !== false) void open(row)
}
function closeDetail() {
  if (editor.value?.mayLeave() !== false) dialog.value?.close()
}
function onKey(event: KeyboardEvent) {
  if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.isComposing ||
    (event.target instanceof Element && event.target.closest('input,select,textarea,[contenteditable],.table-wrap'))) return
  if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
    event.preventDefault()
    step(event.key === 'ArrowRight' ? 1 : -1)
  }
}
function onClose() {
  if (!selected.value || dialog.value?.open) return
  dialog.value?.parentElement?.querySelector<HTMLButtonElement>('tr.active button')?.focus({ preventScroll: true })
  selected.value = undefined
}
</script>

<template>
  <section class="anomaly" v-if="!data.review" :aria-label="title" :class="{ separate }">
    <div class="head">
      <h3>{{ title }}</h3>
      <select v-if="runs.length > 1" aria-label="检测结果" v-model="method">
        <option v-for="(r,i) in runs" :key="i" :value="i">{{ [r.method, r.field, r.points[0]?.file].filter(Boolean).join(' · ') || '检测结果 ' + (i+1) }}</option>
      </select>
      <span v-else-if="run?.method" class="note">{{ run.method }}</span>
    </div>
    <p v-if="run && !data.sample" class="note">
      <strong v-if="source === 'mock' || run.source === 'mock'">模拟结果 · </strong>
      <strong v-else-if="source === 'replay' || run.source === 'replay'">缓存回放 · </strong>
      <strong v-else-if="run.source === 'D'">D 的检测结果 · </strong>
      {{ separate ? 'IQR 统计线索单独展示，不计入本栏。' : '按后端返回的检测结果展示。' }}
    </p>
    <p class="note" v-if="range">参考范围 {{ range }}，超出范围仅作标记，原值保留。</p>
    <p v-else-if="run?.threshold != null" class="note">分数参考阈值 {{ run.threshold }}，仅按明确返回的标记或规则证据识别异常。</p>
    <template v-if="checks && split">
      <div class="metrics split" aria-label="异常数据概览">
        <div><span>数据总行数</span><b>{{ checks.total }}</b></div>
        <div><span>预测异常</span><b>{{ checks.high }}</b></div>
        <div><span>普通复核</span><b>{{ checks.ordinary }}</b></div>
        <div><span>仅缺失</span><b>{{ split.missingOnly }}</b></div>
        <div><span>未标记</span><b>{{ split.unflagged }}</b></div>
      </div>
      <p class="note">每行只归入一类。<template v-if="checks.total">预测异常占 {{ percent(checks.high / checks.total) }}。</template>
        <template v-if="split.missingRows">共 {{ split.missingCells }} 个缺失单元格，涉及 {{ split.missingRows }} 行，其中 {{ split.missingHigh }} 行同时预测异常，{{ split.missingOrdinary }} 行同时需要普通复核。</template>
        <template v-else>没有缺失单元格。</template>
      </p>
    </template>
    <template v-else-if="checks">
      <div class="metrics checks" aria-label="异常数据概览">
        <div><span>数据总行数</span><b>{{ checks.total }}</b></div>
        <div><span>待核查总数</span><b>{{ checks.review }}</b></div>
        <div><span>优先核查</span><b>{{ checks.high }}</b></div>
        <div><span>普通核查</span><b>{{ checks.ordinary }}</b></div>
      </div>
      <p class="note">待核查总数包含优先核查和普通核查。每行只计一次，核查建议需结合原始数据确认。</p>
    </template>
    <p v-else-if="checks === null" class="notice">核查汇总与逐行证据不一致或不完整，已隐藏分级统计。请核对原始报告。</p>
    <div v-else-if="records.length" class="metrics" aria-label="异常数据概览">
      <div><span>数据总行数</span><b>{{ total ?? '—' }}</b></div>
      <div><span>疑似异常行</span><b>{{ alerts.length }}</b></div>
      <div><span>异常占比</span><b>{{ complete && total ? percent(alerts.length / total) : '—' }}</b></div>
      <div><span>涉及字段</span><b>{{ fields.length || '—' }}</b></div>
      <div><span>待核查行</span><b>{{ alerts.filter(r => r.review).length }}</b></div>
    </div>
    <p v-if="model.conflicts" class="notice">{{ model.conflicts }} 条记录的检测值存在冲突，已隐藏冲突分数和标记。</p>
    <p v-if="records.length && !alerts.length && !complete" class="notice">没有可确认的异常标记。缺少判定时只展示原有分数和观测值。</p>
    <p v-if="records.length && checks === undefined" class="note">按来源和行标识去重，源文件行号单独定位。{{ complete ? '同一行可涉及多种类型和字段。' : '仅统计返回的证据，缺少全量判定时不计算占比。' }}</p>
    <p v-else-if="!records.length && checks === undefined" class="notice">{{ model.groups.length ? '缺少可定位的行标识，请查看统计依据。'
      : separate ? '本次任务未返回独立算法的逐行检测结果。' : '暂无可展示的异常记录或逐行检测结果。' }}</p>
    <details v-for="(issue,i) in model.groups" :key="i">
      <summary>{{ issue.kind }} · {{ issue.locations[0].fields.join('、') }} · 查看统计依据</summary>
      <EvidenceDetail :issue="issue" :index="model.records" />
    </details>
    <template v-if="records.length">
      <AnomalyCharts :rows="records" :run="run" :selected-key="selected?.key" :selected-field="field" :field-order="fieldOrder" @select="open($event,true)"
        @kind="reset(); scope = 'alerts'; kind = $event" @field="reset(); scope = split ? 'detected' : 'alerts'; field = $event" />
      <h3>记录明细</h3>
      <ReviewProgress v-if="counts.total" :counts="counts" :loading="loading" :busy="saving" :error="reviewError"
        @retry="load" @download="download($event,label)" />
      <p v-else-if="data.sample && !reviewTask && alerts.length" class="note">在工作台启动一次数据治理后，可为该次预演保存人工复核。</p>
      <div class="filters">
        <input type="search" v-model="q" placeholder="搜索行标识或文件名" aria-label="搜索异常记录">
        <select v-model="scope" aria-label="记录范围">
          <template v-if="checks && split">
            <option value="high">预测异常（{{ checks.high }}）</option>
            <option value="ordinary">普通复核（{{ checks.ordinary }}）</option>
            <option value="onlyMissing">仅缺失（{{ split.missingOnly }}）</option>
            <option value="unflagged">未标记（{{ split.unflagged }}）</option>
            <option value="missing">含缺失的所有行（{{ split.missingRows }}）</option>
            <option value="detected">异常与复核主字段（{{ checks.high + checks.ordinary }}）</option>
            <option value="alerts">全部问题行（{{ checks.review }}）</option>
          </template>
          <template v-else-if="checks">
            <option value="alerts">全部待核查（{{ checks.review }}）</option>
            <option value="high">优先核查（{{ checks.high }}）</option>
            <option value="ordinary">普通核查（{{ checks.ordinary }}）</option>
          </template>
          <template v-else><option value="alerts">疑似异常</option><option value="review">待核查</option></template>
          <option value="all">全部记录</option>
        </select>
        <select v-model="kind" aria-label="异常类型">
          <option value="">全部类型</option><option v-for="t in kinds" :key="t">{{ t }}</option>
        </select>
        <select v-model="field" aria-label="异常字段">
          <option value="">全部字段</option><option v-for="f in fields" :key="f">{{ f }}</option>
        </select>
        <select v-if="!statistical" v-model="sort" aria-label="异常分数排序">
          <option value="desc">分数从高到低</option><option value="asc">分数从低到高</option><option value="original">原始顺序</option>
        </select>
        <select v-if="canReview" aria-label="人工复核状态" v-model="reviewFilter" :disabled="loading">
          <option value="">全部人工结论</option>
          <option value="pending">未复核</option>
          <option v-for="(text,key) in decisions" :key="key" :value="key">{{ text }}</option>
        </select>
        <button class="inline-link" @click="reset">重置筛选</button>
      </div>
      <p v-if="!visible.length" class="notice">没有符合条件的记录。</p>
      <div v-else class="table-wrap">
        <table aria-label="异常数据明细" class="stack-table">
          <thead><tr><th>记录定位</th><th>字段</th><th>原始值</th><th v-if="!statistical">异常分数</th><th>类型</th><th>状态</th><th v-if="canReview">人工结论</th><th>证据</th></tr></thead>
          <tbody>
            <tr v-for="r in visible" :key="r.key" :class="{ active: selected?.key === r.key }">
              <td data-label="记录定位">{{ rowName(r) }}<small>{{ r.file }}</small></td>
              <td data-label="字段">
                <template v-if="r.fields.length || !r.missingFields || r.priority">{{ r.fields.join('、') || '整行 / 未指定' }}</template>
                <small v-if="r.missingFields" class="missing">缺失 {{ r.missingFields.join('、') }}</small>
              </td>
              <td data-label="原始值"><span :class="{ alert: r.types.length && r.value != null }">{{ r.value ?? '—' }}</span></td>
              <td v-if="!statistical" data-label="异常分数">{{ r.score ?? '—' }}</td>
              <td data-label="类型">{{ r.types.join('、') || '—' }}</td>
              <td data-label="状态"><span :class="r.priority === 'high' ? 'alert' : r.review ? 'review' : r.missingFields ? 'missing' : r.types.length ? 'alert' : ''">{{ label(r) }}</span></td>
              <td v-if="canReview" data-label="人工结论"><span :class="resultOf(r)">{{ loading ? '…' : manualLabel(r) }}</span></td>
              <td data-label="证据"><button class="inline-link" title="单条异常智能分析" @click="open(r)">查看详情</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="pager">
        <span>共 {{ filtered.length }} 条</span>
        <button :disabled="page <= 1" @click="page--">上一页</button>{{ page }} / {{ pages }}
        <button :disabled="page >= pages" @click="page++">下一页</button>
      </div>
      <dialog ref="dialog" :aria-label="title + '详情'" @click.self="closeDetail" @cancel.prevent="closeDetail" @close="onClose" @keydown="onKey">
        <section v-if="selected" class="drawer">
          <div class="drawer-head">
            <div><small>单条异常智能分析</small><h3 aria-live="polite">{{ rowName(selected) }}</h3></div>
            <button v-if="canReview && reviewable(selected)" class="jump" :disabled="loading" @click="editor?.focus()">去复核</button>
            <button aria-label="关闭记录详情" @click="closeDetail"><X :size="20" /></button>
          </div>
          <div class="body" ref="content" tabindex="0">
            <AnomalyDetail :key="selected.key" :row="selected" :status="label(selected)" :data="data" :index="model.records"
              :run="run" :statistical="statistical" :context-for="contextFor">
              <ManualReview v-if="canReview && reviewable(selected)" ref="editor" :item="saved.get(selected.key)"
                :saving="saving || loading" :can-advance="!!nextPending" :submit="saveReview" />
              <p v-else-if="reviewError && reviewable(selected)" role="alert">{{ reviewError }}</p>
            </AnomalyDetail>
          </div>
          <div class="navigation" v-if="position >= 0">
            <button :disabled="position === 0" aria-keyshortcuts="ArrowLeft" @click="step(-1)"><ChevronLeft :size="16" />上一条</button>
            <span aria-live="polite">{{ position + 1 }} / {{ filtered.length }}</span>
            <button :disabled="position + 1 === filtered.length" aria-keyshortcuts="ArrowRight" @click="step(1)">下一条<ChevronRight :size="16" /></button>
          </div>
          <div v-else class="navigation">{{ reviewFilter ? '此记录不符合当前复核筛选，关闭后返回列表。' : '此散点不在当前筛选范围内，关闭后保留列表。' }}</div>
        </section>
      </dialog>
    </template>
  </section>
</template>

<style scoped>
.anomaly {min-width:0;overflow-wrap:anywhere}
.separate {margin-top:22px;border-top:1px solid #e3eaf5}
.head,.filters,.pager {display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.head {justify-content:space-between;margin:18px 0 10px}
.head h3 {font-size:16px;margin:0}
.metrics {display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin:16px 0}
.metrics div {padding:14px;border-radius:10px;background:#f4f7fc;color:#637695;font-size:13px}
.metrics b {display:block;margin-top:6px;font-size:22px;color:#183355;font-variant-numeric:tabular-nums}
.metrics div:nth-child(2) b,.alert {color:#c32c47}
.metrics div:last-child b,.review {color:#a15c0b}
.split div:nth-child(2) {background:#fff1f2}
.split div:nth-child(3) {background:#fff7e9}
.split div:nth-child(3) b {color:#99560c}
.split div:nth-child(4) {background:#f4f0fd}
.split div:nth-child(4) b,.missing {color:#7043a6}
.split div:last-child b {color:#245bc5}
.metrics.checks {grid-template-columns:repeat(4,minmax(0,1fr))}
.checks div:nth-child(2) b {color:#245bc5}
.checks div:nth-child(3) {background:#fff1f2}
.checks div:nth-child(3) b {color:#b52e47}
.checks div:last-child {background:#fff7e9}
.alert,.review {background:#fff0f2;border-radius:5px;padding:3px 6px}
.review {background:#fff4de}
.filters {margin:15px 0}
input,select {border:1px solid #d5e0f0;background:#fff;border-radius:8px;max-width:100%;min-width:0;padding:9px;color:#31476a;font:inherit}
.filters input {flex:1 1 155px}
.filters select {max-width:180px}
small {display:block;color:#72839e;margin-top:4px}
.active {background:#eef5ff}
.confirmed {color:#b62b48}
.normal {color:#126d5e}
.deferred {color:#925806}
.pending {color:#627692}
.drawer-head .jump {margin-left:auto;white-space:nowrap;font-size:13px}
.pager {justify-content:flex-end; margin-top:16px;color:#516581;font-size:13px}
.pager button {color:var(--blue)}
.pager button:disabled {color:#8797af}
.notice {background:#f1f6ff;border-radius:10px;padding:14px;margin:12px 0;color:#325493;line-height:1.65}
dialog {margin:0 0 0 auto;border:0;padding:0;max-width:100%;width:710px;height:100dvh;max-height:100dvh;color:inherit;overflow:hidden}
.drawer {height:100%;display:grid;grid-template-rows:auto minmax(0,1fr) auto;grid-template-columns:minmax(0,1fr)}
.drawer-head,.navigation {display:flex;align-items:center;justify-content:space-between;padding:14px 24px;gap:10px}
.drawer-head {border-bottom:1px solid var(--line)}
.drawer-head h3 {font-size:18px;margin:2px 0 0;overflow:auto;max-height:12dvh}
.drawer-head small {color:var(--blue);font-weight:600}
.drawer button {display:inline-flex;align-items:center;justify-content:center;gap:4px;border-radius:9px;min-height:38px;color:var(--blue);background:#eff5ff;padding:7px 12px}
.drawer button:disabled {color:#7e8fa6;background:#f4f6fa}
.body {overflow:auto;overscroll-behavior:contain}
.navigation {border-top:1px solid var(--line);font-size:13px;color:#566c8b;font-variant-numeric:tabular-nums;padding-bottom:max(14px,env(safe-area-inset-bottom))}
dialog::backdrop {background:#15274960}
@media(max-width:750px) {
  .metrics,.metrics.checks {grid-template-columns:repeat(2,minmax(0,1fr))}
  .metrics:not(.checks) div:first-child {grid-column:1/-1;display:flex;align-items:center;justify-content:space-between}
  .metrics b {font-size:19px}
  .filters select {flex:1 1 42%;max-width:100%}
  .drawer-head,.navigation {padding-inline:14px}
  .drawer button {padding-inline:8px}
}
</style>

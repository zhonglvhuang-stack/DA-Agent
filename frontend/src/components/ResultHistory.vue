<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, ref, shallowRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowLeft, ChevronRight, Download, History, Search, Trash2, X } from '@lucide/vue'
import { isHistoryLink } from '../stores/connection'
import { exportResult, matchesHistorySource, resultLabels, type ResultHistory, type ResultInfo, type SavedResult } from '../utils/resultHistory'

const props = defineProps<{ archive: ResultHistory, sample?: boolean }>()
const router = useRouter()
const SavedTask = import.meta.env.MODE === 'offline' ? null : defineAsyncComponent(() => import('./SavedTask.vue'))
const DiagnosisView = defineAsyncComponent(() => import('../views/DiagnosisView.vue'))
const ExperimentsView = defineAsyncComponent(() => import('../views/ExperimentsView.vue'))
const dialog = ref<HTMLDialogElement>()
const list = shallowRef<ResultInfo[]>([])
const selected = shallowRef<SavedResult>()
const reviewTask = computed(() => selected.value && {
  archive: props.archive, id: selected.value.id, target: selected.value.target,
})
const mode = ref('')
const query = ref('')
const page = ref(1)
const loading = ref(false)
const error = ref('')
const pageSize = 8
const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'medium', hour12: false })
const modes = computed(() => [...new Set(list.value.map(item => item.mode))])
const filtered = computed(() => {
  const term = query.value.trim().toLowerCase()
  return list.value.filter(item => (!mode.value || item.mode === mode.value) &&
    [item.id, item.name, resultLabels[item.mode], item.target.caseId, item.target.datasetId]
      .some(text => text?.toLowerCase().includes(term)))
})
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
watch([mode, query], () => { page.value = 1 })
watch(() => props.archive.saved, id => {
  if (id && dialog.value?.open && !selected.value) void refresh()
})
let revision = 0
async function refresh() {
  const ticket = ++revision
  loading.value = true
  error.value = ''
  selected.value = undefined
  try {
    const items = await props.archive.list()
    if (ticket !== revision) return
    list.value = items
    if (!items.some(item => item.mode === mode.value)) mode.value = ''
    page.value = Math.max(1, Math.min(page.value, Math.ceil(filtered.value.length / pageSize)))
  } catch {
    if (ticket === revision) error.value = '无法读取历史结果，请检查浏览器是否允许此网站存储数据。'
  } finally { if (ticket === revision) loading.value = false }
}
function show() {
  query.value = mode.value = ''
  page.value = 1
  dialog.value?.showModal()
  void refresh()
}
onMounted(() => {
  if (props.archive.hasBatch && isHistoryLink()) show()
})
function closed() {
  revision++
  selected.value = undefined
  if (props.archive.hasBatch && isHistoryLink()) {
    void router.replace({ query: { ...router.currentRoute.value.query, history: undefined } })
  }
}
async function view(item: ResultInfo) {
  const ticket = ++revision
  error.value = ''
  loading.value = true
  try {
    const result = await props.archive.read(item.id)
    if (ticket !== revision) return
    if (!result || result.id !== item.id || (result.kind === 'sample') !== !!props.sample) {
      error.value = '该结果不可用，请刷新列表。'
      return
    }
    if (!matchesHistorySource(result, item)) {
      error.value = '历史明细与所选任务来源不一致，已停止展示和导出。'
      return
    }
    selected.value = result
    await nextTick()
    dialog.value?.scrollTo(0, 0)
  } catch {
    if (ticket === revision) error.value = '无法读取这条本地结果，请重试。'
  } finally { if (ticket === revision) loading.value = false }
}
async function remove(item: ResultInfo) {
  if (!window.confirm('确认删除本浏览器中的「' + item.name + ' · ' + resultLabels[item.mode] + '」？\n任务编号 ' +
    item.id + '\n此条本地记录及关联的人工复核将一并删除，后端任务和源文件保留。')) return
  try {
    await props.archive.remove(item.id)
    await refresh()
  } catch { error.value = '未能删除这条本地记录，请重试。' }
}
</script>

<template>
  <button class="history-link" type="button" @click="show"><History :size="16" />历史结果</button>
  <Teleport to="body">
    <dialog ref="dialog" class="history-dialog" aria-label="历史结果" @close="closed">
      <div class="bar">
        <button v-if="selected" class="back" @click="refresh"><ArrowLeft :size="16" />返回列表</button>
        <h2 v-else><History :size="19" />历史结果</h2>
        <button v-if="selected" class="export" @click="exportResult(selected)"><Download :size="15" />导出 JSON</button>
        <button class="icon-button" aria-label="关闭历史结果" @click="dialog?.close()"><X :size="20" /></button>
      </div>
      <div class="content">
        <p v-if="error" role="alert">{{ error }} <button class="back" @click="refresh">刷新列表</button></p>
        <p v-if="loading" role="status">正在读取本地结果…</p>
        <template v-else-if="selected">
          <div class="record-title">
            <h2>{{ selected.name }} · {{ resultLabels[selected.mode] }}</h2>
            <p>本地只读副本 · {{ dateFormat.format(selected.savedAt) }}
              <span v-if="selected.target.sheetIndex != null"> · 工作表序号 {{ selected.target.sheetIndex }}</span>
            </p>
            <p>任务编号 {{ selected.id }}</p>
          </div>
          <SavedTask v-if="selected.kind === 'remote'" :record="selected" :review-task="reviewTask" />
          <div v-else class="result-body">
            <ExperimentsView :result="selected.body" :tab="0" saved />
            <DiagnosisView :result="selected.body" :tab="3" :review-task="reviewTask" />
          </div>
        </template>
        <template v-else-if="!error">
          <p v-if="archive.importFailed" role="alert">预置历史结果导入失败，仍可查看已有记录。<button class="back" @click="refresh">重试导入</button></p>
          <p v-else-if="archive.hasBatch" class="notice">预置历史结果已导入。新任务和删除操作仅保存在当前浏览器和访问地址下，可导出 JSON 备份。</p>
          <p v-else class="notice">仅保存在当前浏览器和访问地址下{{ sample ? '，这里只列出合成预演' : '，按后端服务隔离' }}。清除站点数据会丢失本地记录，可导出 JSON 备份。</p>
          <div v-if="list.length" class="filters">
            <label><Search :size="16" /><input v-model="query" type="search" aria-label="搜索历史结果" placeholder="搜索案例、文件或任务编号"></label>
            <select v-if="!sample" v-model="mode" aria-label="历史任务类型">
              <option value="">全部类型</option>
              <option v-for="item in modes" :key="item" :value="item">{{ resultLabels[item] }}</option>
            </select>
            <span>{{ filtered.length }} 条结果</span>
          </div>
          <p v-if="!filtered.length" class="empty">{{ list.length ? '没有符合条件的记录。' : '暂无已保存结果。成功执行后，结果将自动保存在这里。' }}</p>
          <div v-for="item in visible" :key="item.id" class="row">
            <button class="open" @click="view(item)">
              <span class="type" :class="item.mode">{{ resultLabels[item.mode] }}</span>
              <span class="source"><strong>{{ item.name }}</strong>
                <small v-if="item.target.sheetIndex != null">工作表序号 {{ item.target.sheetIndex }}</small>
                <small>{{ item.id }}</small>
              </span>
              <span class="info">{{ item.summary }}<small>{{ dateFormat.format(item.savedAt) }}</small></span>
              <ChevronRight :size="17" />
            </button>
            <button class="icon-button" :aria-label="'删除本地记录 ' + item.id" title="删除本地记录" @click="remove(item)"><Trash2 :size="15" /></button>
          </div>
          <div v-if="filtered.length > pageSize" class="pages">
            <button :disabled="page === 1" @click="page--">上一页</button>
            {{ page }} / {{ Math.ceil(filtered.length / pageSize) }}
            <button :disabled="page * pageSize >= filtered.length" @click="page++">下一页</button>
          </div>
        </template>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.history-link, .bar, .back, .export, .row, .open, .filters, .filters label, .pages { display: flex; align-items: center; gap: 8px; }
.history-link, .export { color: #2259c7; border: 1px solid #cfddfa; border-radius: 8px; background: #fff; padding: 7px 11px; font-size: 13px; white-space: nowrap; }
.history-link:hover, .export:hover, .row:hover { background: #f4f8ff; }
.history-dialog { width: min(1060px, 95vw); max-width: none; max-height: 89dvh; padding: 0; border: none; border-radius: 16px; color: #1b3153; margin: auto; overscroll-behavior: contain; }
.history-dialog::backdrop { background: #10294b63; }
.bar { position: sticky; top: 0; z-index: 3; background: #fff; border-bottom: 1px solid var(--line); padding: 14px 24px; }
.bar > :first-child { margin-right: auto; }
.bar h2 svg, .back, .pages button { color: var(--blue); }
.content { padding: 20px 24px; overflow-wrap: anywhere; }
.notice, .record-title p, .filters, .empty { color: #5c7090; font-size: 13px; line-height: 1.65; }
.record-title { padding-bottom: 16px; }
.record-title p { margin-top: 5px; }
.filters { flex-wrap: wrap; margin: 16px 0 8px; }
.filters label, .filters select { padding: 7px 10px; border: 1px solid #d6e0f2; border-radius: 8px; background: white; }
.filters label { flex: 1 1 230px; max-width: 360px; min-width: 0; }
.filters label:focus-within { outline: 2px solid var(--blue); }
.filters input { border: none; min-width: 0; flex: 1; outline: none; color: #203a60; }
.filters span { margin-left: auto; }
.empty { padding: 42px 10px; text-align: center; }
.row { border-bottom: 1px solid var(--line); }
.row > .icon-button { color: #74829a; flex: none; }
.row > .icon-button:hover, [role=alert] { color: #b53848; }
.open { flex: 1; min-width: 0; text-align: left; padding: 14px 0; gap: 15px; }
.open small { display: block; color: #657792; margin-top: 4px; font-size: 12px; }
.type { font-size: 13px; padding: 4px 8px; color: #2f60c1; background: #edf3ff; border-radius: 6px; flex: none; }
.type.anomaly { background: #fff0e1; color: #964f08; }
.type.completion { background: #e2f7f1; color: #08725c; }
.info { margin-left: auto; text-align: right; font-size: 13px; line-height: 1.55; }
.pages { gap: 14px; justify-content: center; margin: 16px auto 0; }
.pages button:disabled { opacity: .45; }
@media (max-width: 670px) {
  .bar, .content { padding: 12px; }
  .open { display: grid; grid-template-columns: minmax(0,1fr) auto; gap: 7px; }
  .source, .info { grid-column: 1; text-align: left; margin: 0; }
  .type { justify-self: start; }
  .open > svg { grid-column: 2; grid-row: 2; }
  .history-link { padding: 6px 8px; }
}
</style>

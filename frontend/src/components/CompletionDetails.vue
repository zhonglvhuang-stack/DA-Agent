<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight, Search, TableProperties } from '@lucide/vue'
import type { completionDetails } from '../utils/savedTask'
import { rankedFieldColors } from '../utils/chartStyle'

const props = defineProps<{ details: NonNullable<ReturnType<typeof completionDetails>> }>()
const field = ref('')
const query = ref('')
const reviewOnly = ref(false)
const page = ref(1)
const pageSize = 6
const rowCount = computed(() => new Set(props.details.cells.map(cell => cell.row_id)).size)
const fields = computed(() => {
  const counts = new Map<string, number>()
  for (const { column_name: name } of props.details.cells) counts.set(name, (counts.get(name) ?? 0) + 1)
  return [...counts].map(([name, count]) => ({ name, count }))
})
const colors = computed(() => rankedFieldColors(fields.value.map(item => item.name), props.details.fieldOrder))
const rows = computed(() => {
  const warnings = new Map(props.details.warnings.map(item => [JSON.stringify([String(item.line), item.field]), item.reason]))
  return props.details.cells.map(cell => ({
    ...cell, reason: warnings.get(JSON.stringify([cell.row_id, cell.column_name])),
  }))
})
const matches = computed(() => rows.value.filter(cell =>
  (!field.value || cell.column_name === field.value) &&
  (!query.value.trim() || cell.row_id === query.value.trim()) &&
  (!reviewOnly.value || cell.reason)))
const pages = computed(() => Math.ceil(matches.value.length / pageSize))
const start = computed(() => (page.value - 1) * pageSize)
const visible = computed(() => matches.value.slice(start.value, start.value + pageSize))
function reset() {
  field.value = ''
  query.value = ''
  reviewOnly.value = false
  page.value = 1
}
watch(() => props.details, reset)
watch([field, query, reviewOnly], () => { page.value = 1 })
</script>

<template>
  <section class="completion result-body" aria-label="补全明细">
    <header>
      <h3><TableProperties :size="18" />补全明细</h3>
      <span class="note">{{ [details.file, details.method].filter(Boolean).join(' · ') }}</span>
    </header>
    <p v-if="details.error" class="message warn">{{ details.error }}</p>
    <p v-else-if="!details.cells.length" class="note">本次任务没有补全任何单元格。</p>
    <template v-else>
      <p class="totals">
        共补全 <b>{{ details.cells.length }}</b> 个单元格，涉及 <b>{{ rowCount }}</b> 行、<span><b>{{ fields.length }}</b> 个字段</span>
        <span class="hint">仅列出原始缺失位置，补全值为模型预测。</span>
      </p>
      <div class="filters">
        <div v-if="fields.length <= 6" class="chips" role="group" aria-label="按补全字段筛选">
          <button :aria-pressed="!field" @click="field = ''">全部字段 <b>{{ details.cells.length }}</b></button>
          <button v-for="item in fields" :key="item.name" :aria-pressed="field === item.name" @click="field = item.name">
            <i :style="{ background: colors.get(item.name) }"></i>{{ item.name }} <b>{{ item.count }}</b>
          </button>
        </div>
        <select v-else v-model="field" class="filter" aria-label="按补全字段筛选">
          <option value="">全部字段（{{ details.cells.length }}）</option>
          <option v-for="item in fields" :key="item.name" :value="item.name">{{ item.name }}（{{ item.count }}）</option>
        </select>
        <label class="search"><Search :size="15" />
          <input v-model="query" type="search" placeholder="精确查找行标识" aria-label="查找补全行标识">
        </label>
        <label v-if="details.warnings.length" class="review">
          <input v-model="reviewOnly" type="checkbox">仅看需复核（{{ details.warnings.length }}）
        </label>
        <button v-if="field || query || reviewOnly" class="inline-link" @click="reset">清空筛选</button>
      </div>
      <div v-if="visible.length" class="table-wrap">
        <table class="stack-table" aria-label="逐格补全明细">
          <thead><tr>
            <th>行标识（row_id）</th><th>字段</th><th>补全前</th><th>补全后</th>
            <th v-if="details.warnings.length">复核提示</th>
          </tr></thead>
          <tbody>
            <tr v-for="(cell, i) in visible" :key="start + i">
              <td data-label="行标识">{{ cell.row_id }}</td>
              <td><i :style="{ background: colors.get(cell.column_name) }"></i>{{ cell.column_name }}</td>
              <td data-label="补全前" class="neutral">缺失</td>
              <td data-label="补全后" class="value">{{ cell.after }}</td>
              <td v-if="details.warnings.length" class="wide" :class="{ caution: cell.reason }" data-label="复核提示">
                {{ cell.reason || '—' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="empty" role="status">没有符合条件的补全记录，请检查行标识或清空筛选。</p>
      <div v-if="matches.length" class="pager">
        <span class="note" role="status">显示 {{ start + 1 }}–{{ start + visible.length }} / {{ matches.length }} 个单元格</span>
        <div v-if="pages > 1">
          <button :disabled="page === 1" aria-label="上一页补全明细" @click="page--"><ChevronLeft :size="16" /></button>
          <select v-model="page" aria-label="补全明细页码">
            <option v-for="n in pages" :key="n" :value="n">{{ n }} / {{ pages }}</option>
          </select>
          <button :disabled="page === pages" aria-label="下一页补全明细" @click="page++"><ChevronRight :size="16" /></button>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.completion { min-width: 0; margin: 20px 0; padding: 17px; border: 1px solid var(--line); border-radius: 12px; }
header, h3, .filters, .chips, .chips button, .search, .review { display: flex; align-items: center; gap: 8px; }
header, .filters, .chips { flex-wrap: wrap; }
header { justify-content: space-between; overflow-wrap: anywhere; }
h3 svg, .totals b { color: var(--blue); }
.totals { color: #344a69; line-height: 1.9; margin: 8px 0 14px; font-size: 14px; }
.totals b { font-size: 16px; font-variant-numeric: tabular-nums; }
.totals span { white-space: nowrap; }
.totals .hint { margin-left: 10px; font-size: 13px; color: #61728b; white-space: normal; }
.filters { margin-bottom: 13px; font-size: 13px; gap: 10px 14px; }
.chips, .filter { max-width: 100%; }
.chips button, .search, .pager button, .pager select { background: white; border: 1px solid #dce5f2; color: #425775; border-radius: 7px; padding: 7px 10px; font-size: 13px; }
.chips button { max-width: 100%; overflow-wrap: anywhere; }
.chips button[aria-pressed=true] { background: #edf3ff; border-color: #b9cffb; color: #225ac6; }
.chips button:hover, .pager button:enabled:hover { background: #f2f6ff; }
i { display: inline-block; flex: none; width: 8px; height: 8px; border-radius: 50%; }
td i { margin-right: 7px; vertical-align: 1px; }
.search { margin-left: auto; min-width: 0; color: #72839e; }
.search input { border: 0; outline: none; min-width: 0; width: 134px; padding: 0; font: inherit; color: #263b5c; }
.search:focus-within { outline: 2px solid var(--blue); }
.review, .caution { color: #945208; }
.review { cursor: pointer; }
.review input { margin: 0; accent-color: var(--blue); }
.completion td { white-space: normal; overflow-wrap: anywhere; padding-block: 9px; }
.value { font-weight: 600; color: #1d477e; }
.empty { padding: 24px 10px; background: #f6f8fc; text-align: center; color: #5a708f; font-size: 13px; }
.completion .pager { margin-top: 10px; }
.pager button { display: flex; padding: 6px; }
.pager select { padding: 5px; }
@media (max-width: 700px) {
  .completion { padding: 12px 10px; }
  .totals .hint { display: block; margin-left: 0; }
  .search { margin: 0; flex: 1 1 160px; }
  .search input { flex: 1; }
  .chips button { padding: 6px 8px; }
  .completion .stack-table tr td { padding: 0; }
  .completion .stack-table tr td.value { grid-column: 1 / -1; text-align: left; }
  .completion .stack-table tr td.wide:not(.caution) { display: none; }
}
</style>

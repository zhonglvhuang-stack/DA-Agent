<script setup lang="ts">
import { computed } from 'vue'
import { FileText, ListChecks, ScanLine, Lightbulb } from '@lucide/vue'
import type { Finding } from '../types/diagnosis'
import { locate, type indexRecords } from '../utils/diagnosis'
import { jsonDataset, lineLabel } from '../utils/datasetFormat'
import JointDistribution from './JointDistribution.vue'

const props = defineProps<{
  issue: Finding
  taskRecommendation?: string
  index: ReturnType<typeof indexRecords>
  review?: boolean
  sample?: boolean
  hideAdvice?: boolean
}>()
const sections = computed(() => props.issue.locations.map(item => {
  const matches = props.review ? [] : item.ids.map(id => ({ id, ...locate(props.index, item.file, id) }))
  const preview = props.review ? undefined : item.preview
  const byLine = !item.ids.length && item.lines.length > 0
  const rows = preview ? preview.map(row => ({ key: row.line, values: row.values }))
    : matches.flatMap(match => match.row ? [{ key: match.id, values: match.row.values }] : [])
  const rowLabel = byLine ? lineLabel(item.file) : props.sample ? '行号' : 'row_id'
  const total = byLine ? item.lines.length : item.ids.length
  const columns = [...new Set(rows.flatMap(row => Object.keys(row.values)))]
  if (!byLine && !props.sample) columns.sort((a, b) => Number(item.fields.includes(b)) - Number(item.fields.includes(a)))
  return { ...item, rows, columns, byLine, rowLabel, total, unresolved: matches.filter(match => !match.row) }
}))
</script>

<template>
  <div class="detail">
    <div v-if="issue.id || issue.severity !== '未标注'" class="meta">
      <span v-if="issue.id">问题编号 {{ issue.id }}</span>
      <span>严重程度 {{ issue.severity }}</span>
    </div>
    <p v-if="review" class="restricted">待复核期间仅展示诊断依据与位置，原始记录和处理结果已隐藏。</p>
    <section v-for="(part, i) in sections" :key="i">
      <h3><FileText :size="17" />数据来源 <small v-if="sections.length > 1">{{ i + 1 }} / {{ sections.length }}</small></h3>
      <dl>
        <dt>来源文件</dt><dd>{{ part.file || '未提供' }}</dd>
        <dt>问题字段</dt><dd>{{ part.fields.join('、') || '未提供' }}</dd>
        <template v-if="!part.byLine"><dt>{{ sample ? '样例行号' : '原行标识' }}</dt><dd>{{ part.ids.join('、') || '未提供' }}</dd></template>
        <template v-if="part.lines.length"><dt>{{ lineLabel(part.file) }}</dt><dd>{{ part.lines.join('、') }}</dd></template>
      </dl>
      <p v-if="part.lines.length && jsonDataset(part.file)" class="note">逻辑行号对应导出表，首条记录为第 2 行。</p>
      <h3><ListChecks :size="17" />判定依据</h3>
      <div v-if="part.basis.length" class="basis"><p v-for="text in part.basis" :key="text">{{ text }}</p></div>
      <p v-else class="note">后端未提供判定规则或统计依据。</p>
      <JointDistribution v-if="!review && i === 0 && issue.distribution?.length"
        :rows="issue.distribution" :fields="part.fields" expanded />
      <template v-if="!review">
        <h3><ScanLine :size="17" />{{ part.byLine ? '源文件记录' : '原始记录' }} <small v-if="part.total && (!part.byLine || part.preview)">已定位 {{ part.rows.length }} / {{ part.total }} 条</small></h3>
        <div v-if="part.rows.length" class="table-wrap" tabindex="0">
          <table aria-label="原始记录" class="stack-table">
            <thead><tr><th>{{ part.rowLabel }}</th><th v-for="col in part.columns" :key="col">{{ col }}</th></tr></thead>
            <tbody><tr v-for="row in part.rows" :key="row.key">
              <td :data-label="part.rowLabel">{{ row.key }}</td>
              <td v-for="col in part.columns" :key="col" :data-label="col"
                :class="{ highlight: part.fields.includes(col) }">{{ Object.hasOwn(row.values, col) ? row.values[col] : '—' }}</td>
            </tr></tbody>
          </table>
        </div>
        <p v-for="entry in part.unresolved" :key="entry.id" class="note">{{ entry.id }} · {{ entry.reason }}</p>
        <p v-if="part.byLine && part.rows.length < part.total" class="note">
          {{ part.preview ? '预览未能匹配全部源行' : '未附带原始预览' }}，{{ jsonDataset(part.file) ? '请按逻辑行号核对导出表。' : '请按来源行号核对原文件。' }}
        </p>
        <p v-else-if="!part.byLine && !part.ids.length" class="note">未提供原行标识，无法定位记录。请根据上方依据复核。</p>
      </template>
      <template v-if="!hideAdvice && (part.suggestions.length || !taskRecommendation)">
        <h3><Lightbulb :size="17" />治理建议</h3>
        <p v-for="text in part.suggestions" :key="text">{{ text }}</p>
        <p v-if="!part.suggestions.length" class="note">后端未提供治理建议。</p>
      </template>
    </section>
    <template v-if="!review && taskRecommendation">
      <h3><Lightbulb :size="17" />任务整体建议</h3>
      <p>{{ taskRecommendation }}</p>
    </template>
  </div>
</template>

<style scoped>
.detail { overflow-wrap: anywhere; line-height: 1.7; }
.meta { display: flex; flex-wrap: wrap; gap: 5px 18px; color: var(--muted); font-size: 13px; }
.restricted { padding: 11px 14px; margin-top: 12px; color: #834510; background: #fff6e6; border-radius: 8px; }
section + section { border-top: 1px solid var(--line); margin-top: 23px; }
h3 { margin: 22px 0 10px; display: flex; align-items: center; gap: 8px; }
h3 svg { color: var(--blue); }
small { font-weight: 400; font-size: 12px; color: #60718b; }
dl { display: grid; grid-template-columns: 85px minmax(0, 1fr); padding: 14px 17px; background: #f6f8fc; gap: 8px; margin: 0; border-radius: 9px; }
dt { color: #5e6e88; }
dd { margin: 0; font-weight: 500; }
.basis { border-left: 3px solid #5183ff; background: #f2f6ff; padding: 11px 15px; border-radius: 0 8px 8px 0; }
.basis p + p { margin-top: 4px; }
.detail .table-wrap { max-height: 320px; }
.detail .highlight { background: #fff1d5; color: #924611; font-weight: 600; }
.detail .note { padding: 2px 0; }
@media (max-width: 655px) {
  .detail .stack-table tr { grid-template-columns: minmax(0, 1fr); }
  .detail .stack-table tbody tr td { text-align: left; }
  .detail .highlight { padding: 3px 6px; border-radius: 4px; }
}
</style>

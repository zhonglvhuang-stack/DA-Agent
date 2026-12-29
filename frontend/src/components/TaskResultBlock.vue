<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { object, type JsonObject } from '../api/http'
import { diagnosticLabel, distributionFields, distributionRows } from '../utils/taskResults'
import JointDistribution from './JointDistribution.vue'

const props = defineProps<{ value: unknown, title: string, diagnostic: boolean, profile?: boolean }>()
const distribution = computed(() => props.profile && object(props.value) ? distributionRows(props.value.distribution) : [])
const entries = computed(() => {
  if (!object(props.value)) return {}
  if (!distribution.value.length) return props.value
  const { distribution: _, issues, ...data } = props.value
  return Array.isArray(issues) ? { ...data, 问题清单: issues.length + ' 项' } : data
})
const page = ref(0)
const size = 10
const rows = computed<JsonObject[]>(() => {
  const data = props.value
  if (!Array.isArray(data)) return []
  if (props.title === '补全预测矩阵' && data.every(Array.isArray)) {
    return data.map((values, index) => Object.fromEntries([
      ['矩阵行序', index + 1], ...values.map((v, i) => ['列 ' + (i + 1), v]),
    ]))
  }
  return data.every(object) ? data : []
})
const visible = computed(() => rows.value.slice(size * page.value, size * page.value + size))
const columns = computed(() => [...new Set(visible.value.flatMap(item => Object.keys(item)))])
function label(key: string) {
  return props.diagnostic ? diagnosticLabel(key) : key
}
function text(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (props.diagnostic) {
    if (Array.isArray(value)) return value.map(text).join(value.some(object) ? '\n\n' : '、') || '—'
    if (object(value)) return Object.entries(value).map(([key, item]) => label(key) + '  ' + text(item)).join('\n')
  }
  return typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value)
}
</script>

<template>
  <article class="block result-body">
    <h3>{{ title }}</h3>
    <template v-if="rows.length && columns.length">
      <div class="table-wrap">
        <table :aria-label="title" :class="{ 'stack-table evidence-table': diagnostic }">
          <thead><tr><th v-for="col in columns" :key="col" :title="col">{{ label(col) }}</th></tr></thead>
          <tbody>
            <tr v-for="(row, index) in visible" :key="index">
              <td v-for="col in columns" :key="col" :data-label="label(col)">{{ text(Object.hasOwn(row, col) ? row[col] : null) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="rows.length > size" class="pager">
        <span>{{ page + 1 }} / {{ Math.ceil(rows.length / size) }} 页 · {{ rows.length }} 项</span>
        <div>
          <button class="icon-button" aria-label="上一页" :disabled="page === 0" @click="page--"><ChevronLeft :size="16" /></button>
          <button class="icon-button" aria-label="下一页" :disabled="(page + 1) * size >= rows.length" @click="page++"><ChevronRight :size="16" /></button>
        </div>
      </div>
    </template>
    <dl v-else-if="object(value)">
      <template v-for="(item, key) in entries" :key="key">
        <dt>{{ label(String(key)) }}</dt>
        <dd>
          <details v-if="!diagnostic && Array.isArray(item) && (item.length > 6 || item.some(object))">
            <summary>展开明细（{{ item.length }} 项）</summary>{{ text(item) }}
          </details>
          <template v-else>{{ text(item) }}</template>
        </dd>
      </template>
      <dt v-if="!Object.keys(value).length">暂无内容</dt>
    </dl>
    <p v-else-if="Array.isArray(value) && !value.length" class="muted">暂无记录</p>
    <p v-else class="body">{{ text(value) }}</p>
    <JointDistribution v-if="distribution.length && object(value)" :rows="distribution" :fields="distributionFields(value.fields)" expanded />
  </article>
</template>

<style scoped>
.block { margin-top: 22px; }
.block h3 { margin-bottom: 11px; }
.block td, .block th { max-width: 420px; min-width: 100px; white-space: pre-wrap; overflow-wrap: anywhere; }
.evidence-table td { vertical-align: top; line-height: 1.65; }
@media (max-width: 655px) {
  .block .evidence-table tbody tr { grid-template-columns: minmax(0, 1fr); }
  .block .evidence-table tbody tr td { display: grid; grid-template-columns: 76px minmax(0, 1fr); gap: 6px;
    min-width: 0; max-width: none; text-align: left; white-space: pre-wrap; }
}
.body, dd { white-space: pre-wrap; line-height: 1.75; max-height: 450px; overflow: auto; }
dl { margin: 0; display: grid; grid-template-columns: minmax(95px, 28%) 1fr; border: 1px solid var(--line); border-radius: 9px; overflow: hidden; }
dt, dd { padding: 11px 14px; line-height: 1.6; margin: 0; }
dt { color: var(--muted); background: #f6f8fc; }
dt, dd { min-width: 0; overflow-wrap: anywhere; }
summary { color: var(--blue); font-size: 13px; cursor: pointer; }
</style>

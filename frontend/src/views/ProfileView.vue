<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import type { Result } from '../types/governance'
import { display, percent } from '../utils/numbers'
import { sampleProfile } from '../utils/chartData'

const SampleChart = defineAsyncComponent(() => import('../components/SampleChart.vue'))
const ProfileCharts = defineAsyncComponent(() => import('../components/ProfileCharts.vue'))
const props = defineProps<{ result: Result, tab: number }>()
const table = computed(() => props.result.table)
const filter = ref('全部记录')
const page = ref(1)
const size = 6
const issueRows = computed(() => new Set(props.result.issues.map(issue => issue.row)))
const filtered = computed(() => table.value.rows.filter(row => {
  if (filter.value === '全部记录') return true
  return (filter.value === '存在问题') === issueRows.value.has(row.index)
}))
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / size)))
const visible = computed(() => filtered.value.slice((page.value - 1) * size, page.value * size))
watch(filter, () => { page.value = 1 })

const fields = computed(() => {
  const { rows, keyLabel, groupLabel, valueLabel } = table.value
  function describe(name: string, type: string, values: (string | number | null)[]) {
    const valid = values.filter(value => value !== null)
    return { name, type, valid: valid.length, distinct: new Set(valid).size, missing: values.length - valid.length }
  }
  return [
    describe(keyLabel, '文本', rows.map(row => row.key)),
    describe(groupLabel, '分类', rows.map(row => row.group)),
    describe(valueLabel, '数值', rows.map(row => row.value)),
  ]
})
const profile = computed(() => sampleProfile(props.result, fields.value))
const distribution = computed(() => {
  const labels = [...new Set(table.value.rows.map(row => row.group))]
  const counts = labels.map(group => table.value.rows.filter(row => row.group === group).length)
  return { labels, counts }
})
</script>

<template>
  <template v-if="tab === 0">
    <div class="toolbar">
      <p class="note">共 {{ table.rows.length }} 行 · 3 个业务字段 · 行号按原始顺序排列</p>
      <select v-model="filter" class="filter" aria-label="筛选数据记录">
        <option>全部记录</option><option>存在问题</option><option>未发现问题</option>
      </select>
    </div>
    <div class="table-wrap">
      <table aria-label="数据预览" class="stack-table records">
        <thead><tr>
          <th>行号</th><th>{{ table.keyLabel }}</th><th>{{ table.groupLabel }}</th>
          <th>{{ table.valueLabel }}（{{ table.unit }}）</th><th>质量状态</th><th>操作</th>
        </tr></thead>
        <tbody>
          <tr v-for="row in visible" :key="row.index">
            <td class="neutral" data-label="行号">{{ row.index }}</td><td :data-label="table.keyLabel">{{ row.key }}</td>
            <td :data-label="table.groupLabel">{{ row.group }}</td>
            <td :data-label="table.valueLabel + '（' + table.unit + '）'">{{ display(row.value) }}</td>
            <td>
              <span v-for="issue in result.issues.filter(entry => entry.row === row.index)" :key="issue.kind"
                class="label-chip" :data-kind="issue.kind">{{ issue.kind }}</span>
              <span v-if="!issueRows.has(row.index)" class="positive">未发现问题</span>
            </td>
            <td>
              <RouterLink v-if="issueRows.has(row.index)" class="inline-link"
                :to="{ path: '/diagnosis', query: { row: row.index, sample: table.id } }">定位证据</RouterLink>
              <span v-else class="neutral">—</span>
            </td>
          </tr>
          <tr v-if="!visible.length"><td colspan="6">当前筛选下没有记录。</td></tr>
        </tbody>
      </table>
    </div>
    <div class="pager">
      <span class="note">共 {{ filtered.length }} 条记录</span>
      <div>
        <button class="icon-button" aria-label="上一页" :disabled="page === 1" @click="page--"><ChevronLeft :size="17" /></button>
        <span>{{ page }} / {{ pages }}</span>
        <button class="icon-button" aria-label="下一页" :disabled="page >= pages" @click="page++"><ChevronRight :size="17" /></button>
      </div>
    </div>
  </template>
  <template v-else-if="tab === 1">
    <ProfileCharts :profile="profile" />
    <div class="table-wrap">
      <table aria-label="字段统计" class="stack-table">
        <thead><tr><th>字段</th><th>类型</th><th>有效值</th><th>不同取值</th><th>缺失数</th><th>缺失率</th></tr></thead>
        <tbody>
          <tr v-for="field in fields" :key="field.name">
            <td>{{ field.name }}</td><td>{{ field.type }}</td><td data-label="有效值">{{ field.valid }}</td>
            <td data-label="不同取值">{{ field.distinct }}</td><td data-label="缺失数">{{ field.missing }}</td>
            <td data-label="缺失率">{{ percent(field.missing / table.rows.length) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="callout">不同取值仅统计非空项。各字段的缺失率按缺失行数除以 {{ table.rows.length }} 条原始记录计算。</p>
  </template>
  <template v-else>
    <h3>按{{ table.groupLabel }}统计记录数</h3>
    <SampleChart :labels="distribution.labels" :series="[{ name: '记录数', data: distribution.counts }]" unit="行" />
    <p class="note">按原始行计数，包含重复标识和数值缺失的记录。合计 {{ table.rows.length }} 行。</p>
  </template>
</template>

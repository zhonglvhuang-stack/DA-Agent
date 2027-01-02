<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'
import type { Result } from '../types/governance'
import type { Diagnosis, Execution } from '../types/diagnosis'
import type { ReviewTask } from '../utils/manualReview'
import { display } from '../utils/numbers'
import DiagnosticIssues from '../components/DiagnosticIssues.vue'
import ExecutionTimeline from '../components/ExecutionTimeline.vue'
import { sampleDetectors } from '../utils/chartData'
const AnomalyPanel = defineAsyncComponent(() => import('../components/AnomalyPanel.vue'))
const props = defineProps<{ result: Result, tab: number, reviewTask?: ReviewTask }>()
const runs = computed(() => [sampleDetectors(props.result)[1]])
const route = useRoute()
const initialRow = computed(() => route.query.sample === props.result.table.id ? String(route.query.row) : '')
const levels = { 缺失值: '低', 重复标识: '中', 疑似异常: '高' }
const data = computed<Diagnosis>(() => {
  const { table, issues } = props.result
  const file = table.id + '.json'
  const records = table.rows.map(row => ({
    file, id: String(row.index), values: {
      [table.keyLabel]: row.key, [table.groupLabel]: row.group,
      [table.valueLabel]: row.value === null ? '空值' : display(row.value) + ' ' + table.unit,
    },
  }))
  return {
    records, sample: true,
    references: { file, fields: new Map([[table.valueLabel, { lower: props.result.lower, upper: props.result.upper, source: 'sample' }]]) },
    issues: issues.map(issue => {
      const ids = [String(issue.row)]
      if (issue.kind === '重复标识') {
        const row = table.rows.find(item => item.index === issue.row)
        const first = table.rows.find(item => item.key === row?.key)
        if (first && first.index !== issue.row) ids.push(String(first.index))
      }
      return { id: '', title: issue.kind === '疑似异常' ? '数值离群' : '', kind: issue.kind, severity: levels[issue.kind],
        locations: [{ file, fields: [issue.field], ids, lines: [], basis: [issue.evidence], suggestions: [issue.suggestion] }] }
    }),
  }
})
const execution = computed<Execution>(() => {
  const { table, issues, missing, duplicates, affected, lower, upper, detectors } = props.result
  return {
    plan: [{ title: '检查记录标识、缺失值与数值范围', status: 'planned',
      detail: '读取样例后执行固定检查，保留原始行号。自定义治理目标仅作记录。' }],
    calls: [
      { title: '读取样例', status: 'done', tool: '样例读取器', inputs: table.id + '.json',
        detail: '读取 ' + table.rows.length + ' 行数据，保留 ' + [table.keyLabel, table.groupLabel, table.valueLabel].join('、') + '。' },
      { title: '核对质量', status: 'done', tool: '标识与空值检查', inputs: table.keyLabel + '、' + table.valueLabel,
        detail: '识别 ' + duplicates + ' 个重复标识和 ' + missing.length + ' 个缺失值。重复标识仅标记首次之后的记录。' },
      { title: '标记异常', status: 'done', tool: detectors[1].method, inputs: '非空观测值 · 1.5 倍四分位距',
        detail: '标记 ' + detectors[1].indices.length + ' 行疑似异常。范围为 ' + display(lower) + ' 至 ' + display(upper) + ' ' + table.unit + '。' },
      { title: '缺失补全', status: missing.length ? 'done' : 'skipped', tool: '均值与中位数补全',
        detail: missing.length ? '仅补全 ' + missing.length + ' 个空值位置，保留原始异常值。' : '没有缺失值。' },
    ],
    verification: [{ title: '核对证据行号', status: issues.every(issue => table.rows.some(row => row.index === issue.row)) ? 'passed' : 'failed',
      conclusion: '共 ' + issues.length + ' 项问题，涉及 ' + affected + ' 行。仅核对样例中的来源行，未覆盖原始记录。' }],
  }
})
</script>

<template>
  <AnomalyPanel v-if="tab === 3" :data="data" :runs="runs" :total="result.table.rows.length" :review-task="reviewTask"
    :field-order="[result.table.keyLabel, result.table.groupLabel, result.table.valueLabel]"
    :range="display(result.lower) + ' ～ ' + display(result.upper) + ' ' + result.table.unit" />
  <DiagnosticIssues v-else-if="tab !== 2" :data="data" :tab="tab" :initial-row="initialRow" />
  <ExecutionTimeline v-else :execution="execution" sample />
</template>

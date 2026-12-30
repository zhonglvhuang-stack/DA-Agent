<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import type { Message } from '../api/stream'
import { object, type JsonObject } from '../api/http'
import { distributionFields, distributionRows, hasDetectionScore, publicText } from '../utils/taskResults'
import JointDistribution from './JointDistribution.vue'
import { issueKind } from '../utils/backendDiagnosis'

const SampleChart = defineAsyncComponent(() => import('./SampleChart.vue'))
const props = defineProps<{ card: Message, restricted: boolean, truth: boolean, verified?: boolean }>()
const d = computed(() => props.card.data)
function show(value: unknown): string {
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (Array.isArray(value)) return value.map(show).join('、') || '—'
  if (object(value)) return Object.entries(value).filter(([k]) => safe(k)).map(([k, v]) => k + ' ' + show(v)).join(' · ') || '—'
  const s = publicText(value)
  return s && (props.truth || !hasDetectionScore(s)) ? s : '—'
}
function safe(key: string) {
  return !/api.?key|token|secret|password|authorization|headers|raw|prompt|reason|trace|logs?|model|identity|messages|arguments|tool_output|密钥|令牌|模型|选型理由/i.test(key)
}
function items(v: unknown): JsonObject[] {
  if (Array.isArray(v)) return v.filter(object)
  return object(v) ? Object.entries(v).filter(([k]) => safe(k)).map(([key, value]) =>
    object(value) ? { key, ...value } : { key, value }) : []
}
function pairs(v: unknown) {
  return items(v).filter(x => safe(String(x.key ?? x.name ?? '')) && safe(String(x.label ?? ''))
    && (props.truth || !/f1|precision|recall|accuracy|精确率|准确率|召回率/i.test([x.key,x.label,x.name].join(' '))))
}
const attributes = computed(() => {
  const a = d.value
  const fields: [string, unknown][] = [
    ['来源文件', a.file], ['工作表', a.sheet], ['工作表序号', a.sheet_index], ['数据行', a.rows], ['分析字段', a.fields], ['字段类型', a.types],
    ['缺失统计', a.missing], ['重复记录', a.duplicates], ['疑似离群', a.iqr_outliers], ['跳过检查', a.iqr_skipped],
    ['执行计划', a.label], ['工具', a.tool], ['耗时（毫秒）', a.elapsed_ms ?? a.duration_ms],
    ['返回数量', a.count], ['后续操作', a.action],
  ]
  if (!props.restricted) {
    if (object(a.params)) fields.push(['调用参数', a.params])
    if (a.context) fields.push(['检查范围', a.context])
    if (a.completion_mode === 'real_completion' || a.completion_mode === 'controlled_completion') {
      fields.push(['补全方式', a.completion_mode === 'real_completion' ? '真实缺失补全' : '遮蔽评测'], ['参与字段', a.feature_names])
    }
    if (a.tool === 'run_anomaly' && object(a.summary)) {
      const { total_rows: total, alert_count: high, review_count: review } = a.summary
      if (typeof total === 'number' && typeof high === 'number' && typeof review === 'number'
        && [total, high, review].every(Number.isSafeInteger) && 0 <= high && high <= review && review <= total) {
        fields.push(['核查范围', total + ' 行中有 ' + review + ' 行待复核，含 ' + high + ' 行优先核查'])
      }
    }
    if (props.verified && object(a.relationships)) {
      const relation = a.relationships
      fields.push(['候选关系', relation.proposed], ['已采纳关系', relation.accepted], ['回退说明', relation.fallback])
    }
  }
  return fields.filter(([,v]) => v != null && show(v) !== '—')
})
const metrics = computed(() => props.restricted || (props.card.stage === 'verification' && !props.verified)
  ? [] : [...pairs(d.value.metrics), ...pairs(d.value.parameters)])
const cells = computed(() => props.verified ? items(d.value.imputed_cells).slice(0, 10) : [])
const reviews = computed(() => props.verified ? items(d.value.review_rows).slice(0, 10) : [])
const issues = computed(() => items(d.value.issues))
const groups = computed(() => items(d.value.groups))
const distribution = computed(() => props.restricted ? [] : distributionRows(d.value.distribution))
const chart = computed(() => distribution.value.filter(row => row.count != null))
const checks = computed(() => items(d.value.checks))
</script>

<template>
  <div class="structured result-body">
    <div v-if="metrics.length" class="numbers">
      <div v-for="(m,i) in metrics" :key="i" :title="publicText(m.description)">
        <span>{{ show(m.label ?? m.name ?? m.key) }}</span><strong>{{ show(m.display_value ?? m.value) }}</strong>
        <small v-if="m.description">{{ show(m.description) }}</small>
      </div>
    </div>
    <dl v-if="attributes.length">
      <template v-for="[name,v] in attributes" :key="name"><dt>{{ name }}</dt><dd>{{ show(v) }}</dd></template>
    </dl>
    <div v-if="cells.length" class="table-wrap">
      <table aria-label="补全位置示例">
        <caption>已验证的补全位置 · 最多展示 10 处</caption>
        <thead><tr><th>行标识</th><th>字段</th><th>预测值</th></tr></thead>
        <tbody><tr v-for="(row,i) in cells" :key="i">
          <td>{{ show(row.row_id) }}</td><td>{{ show(row.column_name) }}</td><td>{{ show(row.predicted_value) }}</td>
        </tr></tbody>
      </table>
    </div>
    <div v-if="reviews.length" class="table-wrap">
      <table aria-label="待复核记录示例">
        <caption>已验证的复核记录 · 最多展示 10 行，分数仅用于排序</caption>
        <thead><tr><th>行标识</th><th>核查级别</th><th>字段</th><th>类型</th><th>分数</th></tr></thead>
        <tbody><tr v-for="(row,i) in reviews" :key="i">
          <td>{{ show(row.row_id) }}</td><td>{{ row.priority === 'high' ? '优先核查' : '待复核' }}</td>
          <td>{{ show(row.column) }}</td><td>{{ show(row.anomaly_type) }}</td><td>{{ show(row.score) }}</td>
        </tr></tbody>
      </table>
    </div>
    <details v-if="issues.length">
      <summary>待核查问题 · {{ issues.length }} 项</summary>
      <div v-for="(item,i) in issues" :key="i" class="entry">
        <b>{{ show(item.field) }}</b> · {{ show(item.issue) }}
        <span v-if="item.count != null"> · {{ show(item.count) }} 项</span>
        <span v-if="item.status"> · {{ item.status === 'pending' ? '待核查' : show(item.status) }}</span>
        <span v-if="item.id"> · {{ show(item.id) }}</span>
      </div>
    </details>
    <JointDistribution v-if="distribution.length" :rows="distribution" :fields="distributionFields(d.fields)" />
    <SampleChart v-if="chart.length && chart.length <= 24" :labels="chart.map(row => show(row.values))"
      :series="[{ name: '记录数', data: chart.map(row => Number(row.count)) }]" unit="行" />
    <template v-if="groups.length">
      <h5>问题分组</h5>
      <p class="muted">各组可能重叠，不能相加作为问题行数。每组最多展示 10 个源行号。</p>
      <div class="table-wrap">
        <table aria-label="问题分组"><thead><tr><th>类型</th><th>文件</th><th>涉及字段</th><th>总数量</th><th>源行号示例</th></tr></thead>
          <tbody><tr v-for="(row,i) in groups" :key="i"><td>{{ issueKind(row.issue) }}</td><td>{{ show(row.file) }}</td><td>{{ show(row.field) }}</td>
            <td>{{ show(row.count) }}</td><td>{{ show(Array.isArray(row.evidence) ? row.evidence.slice(0,10) : row.evidence) }}</td></tr></tbody>
        </table>
      </div>
    </template>
    <div v-for="(item,i) in checks" :key="i" class="line between check-row">
      <span>{{ show(item.label ?? item.name ?? item.key) }}</span>
      <span class="badge" :class="{ ok: (item.passed ?? item.value) === true, bad: (item.passed ?? item.value) === false }">
        {{ (item.passed ?? item.value) === true ? '通过' : (item.passed ?? item.value) === false ? '未通过' : '待确认' }}
      </span>
    </div>
  </div>
</template>

<style scoped>
.structured { font-size: 13px; line-height: 1.7; min-width: 0; }
dl { display: grid; grid-template-columns: 90px minmax(0, 1fr); gap: 6px 10px; margin: 13px 0 0; }
dt, .numbers span, small { color: #607492; }
dd { margin: 0; white-space: pre-wrap; }
caption { text-align: left; color: #526788; padding-bottom: 6px; }
.numbers { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,150px),1fr)); gap: 10px; margin-top: 13px; }
.numbers div { padding: 10px 14px; background: #f2f7ff; display: grid; border-radius: 8px; }
strong { font-size: 18px; color: #224d97; }
details, .table-wrap, .entry, .check-row, h5 { margin: 10px 0 0; }
.entry, .check-row { padding: 6px 0; border-bottom: 1px solid var(--line); }
h5 { font-size: 14px; }
</style>

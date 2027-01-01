<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import type { Message } from '../api/stream'
import { object, type JsonObject } from '../api/http'
import { distributionFields, distributionRows, hasDetectionScore, publicText } from '../utils/taskResults'
import JointDistribution from './JointDistribution.vue'
import { formatRuleLabel, issueKind } from '../utils/backendDiagnosis'
import { reviewCounts, reviewText, type ReviewPlan } from '../utils/reviewCounts'
import { jsonDataset } from '../utils/datasetFormat'

const SampleChart = defineAsyncComponent(() => import('./SampleChart.vue'))
const props = defineProps<{ card: Message, restricted: boolean, truth: boolean, verified?: boolean, splitPlan?: ReviewPlan | null }>()
const d = computed(() => props.card.data)
function formatRule(row: JsonObject) {
  return formatRuleLabel(row.rule) ?? show(row.rule)
}
function rate(value: unknown) {
  return typeof value === 'number' && value >= 0 && value <= 1 ? +(value * 100).toFixed(2) + '%' : '—'
}
function sample(value: unknown) {
  return show(Array.isArray(value) ? value.slice(0, 10) : value)
}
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
  if (props.card.stage === 'analysis') {
    fields.push(['缺失单元格', a.missing_cells])
    if (object(a.duplicate_summary)) {
      const duplicates = a.duplicate_summary
      fields.push(['涉及重复的行', duplicates.duplicate_rows], ['重复组数', duplicates.duplicate_groups])
      if (!props.restricted) fields.push(['重复行示例', sample(duplicates.row_ids)])
    }
  }
  if (!props.restricted) {
    if (object(a.params)) fields.push(['调用参数', a.params])
    if (a.context) fields.push(['检查范围', a.context])
    if (a.completion_mode === 'real_completion' || a.completion_mode === 'controlled_completion') {
      fields.push(['补全方式', a.completion_mode === 'real_completion' ? '真实缺失补全' : '遮蔽评测'], ['参与字段', a.feature_names])
    }
    if (a.tool === 'run_anomaly' && object(a.summary)) {
      const counts = reviewCounts(a.summary)
      if (counts) fields.push(['核查范围', reviewText(counts)])
      else if ('review_count' in a.summary || 'anomaly_count' in a.summary) fields.push(['核查范围', '核查统计待确认'])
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
const reviews = computed(() => {
  if (!props.verified || props.restricted || props.splitPlan === null) return []
  if (!props.splitPlan) return items(d.value.review_rows).slice(0, 10)
  const plan = props.splitPlan
  const rows: JsonObject[] = (plan.findings ?? []).slice(0, 10)
  for (const [id] of plan.missing ?? []) {
    if (rows.length === 10) break
    if (!plan.priorities.has(id)) rows.push({ row_id: id, priority: 'missing' })
  }
  return rows
})
function reviewLabel(row: JsonObject) {
  if (props.splitPlan) return row.priority === 'high' ? '预测异常' : row.priority === 'review' ? '普通复核' : '仅缺失'
  return row.priority === 'high' ? '优先核查' : row.priority === 'review' ? '普通核查' : '待核查'
}
const issues = computed(() => items(d.value.issues))
const groups = computed(() => items(d.value.groups))
const lineTitle = computed(() => groups.value.some(row => jsonDataset(publicText(row.file ?? d.value.file))) ? '逻辑行号' : '源行号')
const profile = computed(() => {
  const a = props.card.stage === 'analysis' ? d.value : {}
  return {
    columns: items(a.columns), missing: items(a.missing_summary),
    numeric: items(a.numeric_summary), formats: items(a.format_checks),
  }
})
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
    <details v-if="profile.columns.length || profile.missing.length || profile.numeric.length || profile.formats.length">
      <summary>字段统计与格式检查</summary>
      <div v-if="profile.columns.length" class="table-wrap">
        <table aria-label="字段统计"><thead><tr><th>字段</th><th>类型</th><th>非空</th><th>缺失</th><th>缺失率</th><th>不同值</th></tr></thead>
          <tbody><tr v-for="(col,i) in profile.columns" :key="i">
            <td>{{ show(col.name ?? col.key) }}</td><td>{{ show(col.dtype ?? col.kind) }}</td>
            <td>{{ show(col.non_null) }}</td><td>{{ show(col.null_count) }}</td>
            <td>{{ rate(col.null_rate) }}</td><td>{{ show(col.unique_count) }}</td>
          </tr></tbody>
        </table>
      </div>
      <div v-if="profile.missing.length" class="table-wrap">
        <table aria-label="缺失统计"><thead><tr><th>缺失字段</th><th>数量</th><th>缺失率</th><th v-if="!restricted">行标识示例</th></tr></thead>
          <tbody><tr v-for="(field,i) in profile.missing" :key="i">
            <td>{{ show(field.key) }}</td><td>{{ show(field.null_count) }}</td><td>{{ rate(field.null_rate) }}</td>
            <td v-if="!restricted">{{ sample(field.row_ids_sample) }}</td>
          </tr></tbody>
        </table>
      </div>
      <div v-if="profile.numeric.length" class="table-wrap">
        <table aria-label="数值统计"><thead><tr><th>数值字段</th><th>数量</th><th>均值</th><th>标准差</th>
          <th>最小值</th><th>Q1</th><th>中位数</th><th>Q3</th><th>最大值</th></tr></thead>
          <tbody><tr v-for="(field,i) in profile.numeric" :key="i">
            <td v-for="key in ['key','count','mean','std','min','q1','median','q3','max']" :key="key">{{ show(field[key]) }}</td>
          </tr></tbody>
        </table>
      </div>
      <div v-if="profile.formats.length" class="table-wrap">
        <table aria-label="格式检查"><thead><tr><th>字段</th><th>格式问题</th><th>命中次数</th></tr></thead>
          <tbody><tr v-for="(row,i) in profile.formats" :key="i">
            <td>{{ show(row.field) }}</td><td>{{ formatRule(row) }}</td><td>{{ show(row.count) }}</td>
          </tr></tbody>
        </table>
      </div>
    </details>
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
      <table aria-label="待核查记录示例">
        <caption>已验证的待核查记录 · 最多展示 10 行，分数仅用于排序</caption>
        <thead><tr><th>行标识</th><th>核查级别</th><th>字段</th><th>类型</th><th>分数</th><th v-if="splitPlan">缺失字段</th></tr></thead>
        <tbody><tr v-for="(row,i) in reviews" :key="i">
          <td>{{ show(row.row_id) }}</td><td>{{ reviewLabel(row) }}</td>
          <td>{{ show(row.column) }}</td><td>{{ show(row.anomaly_type) }}</td><td>{{ show(row.score) }}</td>
          <td v-if="splitPlan">{{ show(Array.from(splitPlan.missing?.get(publicText(row.row_id)) ?? [])) }}</td>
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
      <p class="muted">各组可能重叠，不能相加作为问题行数。每组最多展示 10 个{{ lineTitle }}。</p>
      <div class="table-wrap">
        <table aria-label="问题分组"><thead><tr><th>类型</th><th>文件</th><th>涉及字段</th><th>总数量</th><th>{{ lineTitle }}示例</th></tr></thead>
          <tbody><tr v-for="(row,i) in groups" :key="i"><td>{{ issueKind(row.issue ?? row.issue_type) }}
            <template v-if="(row.issue ?? row.issue_type) === 'type_or_format_error' && row.rule"> · {{ formatRule(row) }}</template>
          </td><td>{{ show(row.file) }}</td><td>{{ show(row.field) }}</td>
            <td>{{ show(row.count) }}</td><td>{{ sample(row.evidence) }}</td></tr></tbody>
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

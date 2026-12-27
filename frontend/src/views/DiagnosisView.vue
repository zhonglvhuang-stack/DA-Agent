<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { FileSearch } from '@lucide/vue'
import type { Result } from '../types/governance'
import { display } from '../utils/numbers'

const props = defineProps<{ result: Result, tab: number }>()
const emit = defineEmits<{ select: [tab: number] }>()
const route = useRoute()
const filter = ref('全部问题')
const table = computed(() => props.result.table)
const requested = route.query.sample === table.value.id ? Number(route.query.row) : 0
const active = ref(Math.max(0, props.result.issues.findIndex(issue => issue.row === requested)))
const selected = computed(() => props.result.issues[active.value])
const row = computed(() => table.value.rows.find(item => item.index === selected.value?.row))
const filtered = computed(() => props.result.issues.filter(issue => filter.value === '全部问题' || issue.kind === filter.value))
const trace = computed(() => [
  ['读取样例', '读取 ' + table.value.rows.length + ' 行记录和 3 个业务字段，保留原始行号。'],
  ['核对质量', '逐行检查标识与空值，识别 ' + props.result.duplicates + ' 个重复标识和 ' + props.result.missing.length + ' 个缺失值。'],
  ['标记异常', '以非空数据计算四分位距，标记 ' + props.result.detectors[1].indices.length + ' 行疑似异常。'],
  ['汇总证据', '共 ' + props.result.issues.length + ' 项问题，涉及 ' + props.result.affected + ' 行。未覆盖原始记录。'],
])
</script>

<template>
  <template v-if="tab === 0">
    <div class="toolbar">
      <p class="note">{{ filtered.length }} 项问题 · 重复标识仅标记首次之后的记录</p>
      <select v-model="filter" class="filter" aria-label="筛选问题类型">
        <option>全部问题</option><option>缺失值</option><option>重复标识</option><option>疑似异常</option>
      </select>
    </div>
    <div class="table-wrap">
      <table aria-label="问题清单" class="stack-table issues">
        <thead><tr><th>来源行</th><th>问题类型</th><th>涉及字段</th><th>证据摘要</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="issue in filtered" :key="issue.row + issue.kind">
            <td>第 {{ issue.row }} 行</td><td><span class="label-chip" :data-kind="issue.kind">{{ issue.kind }}</span></td>
            <td>{{ issue.field }}</td><td class="summary">{{ issue.evidence }}</td>
            <td><button class="inline-link" @click="active = result.issues.indexOf(issue); emit('select', 1)">查看证据</button></td>
          </tr>
          <tr v-if="!filtered.length"><td colspan="5">没有符合条件的问题。</td></tr>
        </tbody>
      </table>
    </div>
  </template>
  <template v-else-if="tab === 1">
    <template v-if="selected && row">
      <div class="toolbar">
        <h3>第 {{ row.index }} 行 · {{ selected.kind }}</h3>
        <select v-model="active" class="filter" aria-label="选择证据">
          <option v-for="(issue, i) in result.issues" :key="i" :value="i">第 {{ issue.row }} 行 · {{ issue.kind }}</option>
        </select>
      </div>
      <div class="table-wrap">
        <table aria-label="原始记录" class="stack-table">
          <thead><tr><th>{{ table.keyLabel }}</th><th>{{ table.groupLabel }}</th><th>{{ table.valueLabel }}（{{ table.unit }}）</th></tr></thead>
          <tbody><tr>
            <td :data-label="table.keyLabel" :class="{ highlight: selected.field === table.keyLabel }">{{ row.key }}</td>
            <td :data-label="table.groupLabel">{{ row.group }}</td>
            <td class="wide" :data-label="table.valueLabel + '（' + table.unit + '）'"
              :class="{ highlight: selected.field === table.valueLabel }">{{ row.value === null ? '空值' : display(row.value) }}</td>
          </tr></tbody>
        </table>
      </div>
      <div class="callout">
        <strong><FileSearch :size="17" />判定依据</strong>
        <p>{{ selected.evidence }}</p>
        <p>{{ selected.suggestion }}</p>
      </div>
    </template>
    <p v-else class="note">样例中没有需要复查的记录。</p>
  </template>
  <template v-else>
    <p class="note">以下为本地规则的计算步骤，未调用在线智能体。</p>
    <ol>
      <li v-for="([name, detail], i) in trace" :key="i">
        <span>{{ i + 1 }}</span><div><h3>{{ name }}</h3><p class="note">{{ detail }}</p></div>
      </li>
    </ol>
  </template>
</template>

<style scoped>
.summary { white-space: normal; min-width: 190px; }
.highlight { background: #fff4df; color: #9b4e12; font-weight: 600; }
strong { display: inline-flex; gap: 7px; align-items: center; }
ol { list-style: none; margin: 22px 0 0; padding: 0; }
li { display: flex; align-items: flex-start; gap: 14px; position: relative; }
li + li { margin-top: 20px; }
li span { flex: none; width: 30px; height: 30px; background: #eaf1ff; color: var(--blue); border-radius: 50%; display: grid; place-items: center; font-weight: 600; }
li:not(:last-child)::after { content: ''; position: absolute; left: 14px; top: 32px; bottom: -18px; width: 2px; background: #eaf1ff; }
li h3 { margin-bottom: 5px; }
</style>

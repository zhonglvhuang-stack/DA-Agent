<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Search } from '@lucide/vue'
import { decisions, hintLevels, type BaselineCase, type BaselineSummary, type Decision,
  type DecisionCounts, type HintLevel } from '../types/benchmark'
import { verdicts } from '../utils/benchmark'

const props = defineProps<{ summary: BaselineSummary, preset: boolean }>()
const total = computed(() => props.summary.overall)
const platforms = computed(() => Object.keys(props.summary.byPlatform))
const groups = computed(() => [
  { name: '提示等级', rows: hintLevels.map(key => ({ key, counts: props.summary.byHint[key] })) },
  { name: '数据平台', rows: platforms.value.map(key => ({ key, counts: props.summary.byPlatform[key] })) },
])
const rate = (row: DecisionCounts, partial = false) =>
  ((row.success + (partial ? row.partially : 0)) / row.total * 100).toFixed(2) + '%'

const query = ref(''), platform = ref('')
const level = ref<HintLevel | ''>('')
const decision = ref<Decision | ''>('')
const page = ref(1), size = 10
const matches = (row: BaselineCase, h: HintLevel) => (!level.value || h === level.value)
  && (!decision.value || row.hints[h] === decision.value)
const filtered = computed(() => {
  const text = query.value.trim().toLowerCase()
  const rows = props.summary.rows.filter(row => (!platform.value || row.platform === platform.value)
    && (!text || row.id.toLowerCase().includes(text) || row.platform.toLowerCase().includes(text)))
  const results = rows.map(row => ({ row, hits: hintLevels.filter(h => matches(row, h)) })).filter(r => r.hits.length)
  return { results, count: results.reduce((sum, r) => sum + r.hits.length, 0) }
})
const visible = computed(() => filtered.value.results.slice((page.value - 1) * size, page.value * size))
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.results.length / size)))
function reset() {
  query.value = platform.value = level.value = decision.value = ''
  page.value = 1
}
watch(() => props.summary, reset)
watch([query, platform, level, decision], () => { page.value = 1 })
</script>

<template>
  <section class="baseline" aria-label="基线评测">
    <h3>基线概览</h3>
    <dl aria-label="基线统计">
      <div><dt>案例数</dt><dd>{{ summary.rows.length }}</dd><small>{{ platforms.length }} 个平台</small></div>
      <div><dt>裁决总数</dt><dd>{{ total.total }}</dd><small>每案 {{ hintLevels.length }} 档提示</small></div>
      <div class="strict"><dt>严格成功率</dt><dd>{{ rate(total) }}</dd><small>{{ total.success }} / {{ total.total }} 条</small></div>
      <div><dt>含部分成功</dt><dd>{{ rate(total, true) }}</dd><small>{{ total.success + total.partially }} / {{ total.total }} 条</small></div>
    </dl>
    <p class="note">每个案例在每档提示下计 1 条裁决。两项比例都以裁决总数为分母，严格成功率只计成功，右侧比例另计部分成功。当前仅有基线，尚无同配置的改进版评分。</p>
    <div class="heading">
      <h3>裁决分布</h3>
      <div class="legend"><span v-for="d in decisions" :key="d" :class="d">{{ verdicts[d] }} <b>{{ total[d] }}</b></span></div>
    </div>
    <table v-for="group in groups" :key="group.name" :aria-label="'按' + group.name + '统计裁决'" class="distribution">
      <caption>按{{ group.name }}统计</caption>
      <thead><tr><th>{{ group.name }}</th><th>裁决占比</th>
        <th v-for="d in decisions" :key="d">{{ verdicts[d] }}</th><th>总数</th><th>严格成功率</th><th>含部分成功</th></tr></thead>
      <tbody><tr v-for="{ key, counts } in group.rows" :key="key">
        <th scope="row">{{ group.name === '提示等级' ? '等级 ' : '' }}{{ key }}</th>
        <td><div class="stack" role="img" :aria-label="key + ' · 成功 ' + counts.success + '，部分成功 ' + counts.partially + '，失败 ' + counts.failed">
          <i v-for="d in decisions" :key="d" :class="d" :style="{ width: counts[d] / counts.total * 100 + '%' }" />
        </div></td>
        <td v-for="d in decisions" :key="d" :class="d" :data-label="verdicts[d]">{{ counts[d] }}</td>
        <td data-label="总数">{{ counts.total }}</td>
        <td data-label="严格成功率"><b>{{ rate(counts) }}</b></td>
        <td data-label="含部分成功">{{ rate(counts, true) }}</td>
      </tr></tbody>
    </table>
    <div class="heading">
      <h3>案例明细</h3>
      <span role="status">匹配 {{ filtered.results.length }} 个案例 · {{ filtered.count }} 条裁决</span>
    </div>
    <div class="filters">
      <label><Search :size="15" /><input v-model="query" type="search" placeholder="案例编号或平台" aria-label="搜索评测案例"></label>
      <select v-model="platform" aria-label="筛选数据平台"><option value="">全部平台</option>
        <option v-for="name in platforms" :key="name">{{ name }}</option></select>
      <select v-model="level" aria-label="筛选提示等级"><option value="">全部等级</option>
        <option v-for="h in hintLevels" :value="h" :key="h">等级 {{ h }}</option></select>
      <select v-model="decision" aria-label="筛选评测结果"><option value="">全部判定</option>
        <option v-for="d in decisions" :value="d" :key="d">{{ verdicts[d] }}</option></select>
      <button @click="reset">重置筛选</button>
    </div>
    <p class="note"><template v-if="preset">预置案例使用匿名编号。</template>筛选只影响明细，浅灰色表示同一案例的其他裁决。</p>
    <p v-if="!visible.length" class="feedback">没有符合条件的案例</p>
    <template v-else>
      <table aria-label="基线案例明细" class="matrix">
        <thead><tr><th>案例编号</th><th>平台</th><th v-for="h in hintLevels" :key="h">等级 {{ h }}</th></tr></thead>
        <tbody><tr v-for="{ row, hits } in visible" :key="row.id">
          <th scope="row">{{ row.id }}</th><td>{{ row.platform }}</td>
          <td v-for="h in hintLevels" :key="h" :data-label="'等级 ' + h">
            <span :class="hits.includes(h) ? row.hints[h] : 'other'">{{ verdicts[row.hints[h]] }}</span>
          </td>
        </tr></tbody>
      </table>
      <div class="pager"><button :disabled="page === 1" @click="page--">上一页</button>
        {{ page }} / {{ pages }}<button :disabled="page === pages" @click="page++">下一页</button></div>
    </template>
  </section>
</template>

<style scoped>
.baseline { container-type: inline-size; font-size: 13px; color: #405777; }
h3 { font-size: 16px; color: #1c3355; }
.note { line-height: 1.7; margin: 8px 0; }
dl { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 12px 0; }
dl div { background: #f4f7fc; border-radius: 10px; padding: 14px 16px; }
dl .strict { background: #e7f8f2; color: #08725e; }
dd { margin: 4px 0; font-size: 26px; font-weight: 650; color: #193962; }
.strict dd { color: inherit; }
small { font-size: 12px; }
.heading, .filters, .legend, .pager, label, .legend span { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.heading { margin: 22px 0 12px; justify-content: space-between; }
.success { --fill: #07967c; color: #066b57; background: #e2f8f2; }
.partially { --fill: #dd850d; color: #894909; background: #fff3dc; }
.failed { --fill: #da4059; color: #b22944; background: #ffedf0; }
.other { color: #5a6980; background: #eff2f6; }
.legend span { background: transparent; gap: 5px; }
.legend span::before { content: ''; width: 9px; height: 9px; background: var(--fill); border-radius: 3px; }
table { width: 100%; border-collapse: collapse; text-align: right; margin: 10px 0 15px; }
caption { display: none; }
th, td { border-bottom: 1px solid var(--line); padding: 11px 8px; }
th { font-weight: 550; }
thead { background: #f4f7fc; color: #526685; }
th:first-child, .matrix :is(td,th):nth-child(2) { text-align: left; }
.distribution :is(td,th):nth-child(2) { text-align: left; width: 27%; }
.distribution th:first-child { width: 16%; }
.distribution :is(td,th):nth-last-child(-n+2) { width: 12%; }
.distribution td { background: transparent; }
.stack { display: flex; height: 12px; border-radius: 4px; overflow: hidden; }
.stack i { background: var(--fill); }
.matrix th:first-child { width: 25%; }
.matrix span { padding: 4px 8px; border-radius: 6px; font-size: 12px; display: inline-block; }
.filters label, select { min-height: 36px; min-width: 0; padding: 0 10px; border: 1px solid #dce4f1; border-radius: 8px; color: inherit; background: white; font: inherit; }
.filters label { flex: 1 1 164px; max-width: 320px; flex-wrap: nowrap; }
input { border: none; min-width: 0; flex: 1; color: inherit; }
button { color: var(--blue); min-height: 34px; }
button:disabled { color: #8091ac; }
.pager { justify-content: flex-end; gap: 16px; }
@container (max-width: 790px) {
  caption { display: block; text-align: left; padding: 8px; font-weight: 600; background: #f4f7fc; }
  dl { grid-template-columns: repeat(2,minmax(0,1fr)); gap: 8px; }
  dl div { padding: 10px; }
  dd { font-size: 21px; }
  table, tbody { display: block; }
  thead { position: absolute; clip-path: inset(50%); width: 1px; overflow: hidden; }
  tr { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); align-items: center; gap: 8px 2px; border-bottom: 1px solid var(--line); padding-block: 12px; }
  th, td { border: 0; text-align: center; padding: 0; }
  .distribution th:first-child, .matrix th:first-child { grid-column: span 2; width: auto; }
  .distribution :is(td,th):nth-child(2) { grid-row: 2; grid-column: 1/-1; width: auto; }
  .distribution :is(td,th):nth-last-child(-n+2) { width: auto; grid-row: 1; text-align: right; }
  .distribution :is(td,th):nth-last-child(2) { grid-column: 3; }
  .distribution :is(td,th):last-child { grid-column: 4; }
  [data-label]::before { content: attr(data-label); display: block; color: #637591; font-size: 11px; margin-bottom: 3px; }
  .matrix td:nth-child(2) { grid-column: span 2; text-align: right; }
  .matrix span { padding-inline: 4px; }
  .filters { gap: 7px; }
  select { flex: 1 1 100px; max-width: 100%; }
}
@container (max-width: 340px) {
  .distribution th:first-child { grid-column: 1/-1; }
  .distribution :is(td,th):nth-last-child(-n+2) { grid-column: span 2; grid-row: 4; text-align: center; }
}
</style>

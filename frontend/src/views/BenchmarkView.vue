<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ArrowLeft, ChartNoAxesCombined, FileJson, FlaskConical, Search } from '@lucide/vue'
import { useBenchmark } from '../stores/benchmark'
import { standalone } from '../stores/connection'
import type { BenchmarkCase, Verdict, Version } from '../types/benchmark'
import { display, outcomes, sources, summarize, verdicts, versions } from '../utils/benchmark'
import BenchmarkCharts from '../components/BenchmarkCharts.vue'
import BenchmarkDrawer from '../components/BenchmarkDrawer.vue'
import BaselinePanel from '../components/BaselinePanel.vue'

const store = useBenchmark()
const input = ref<HTMLInputElement>()
const version = ref<Version>('improved')
const query = ref('')
const result = ref<Verdict | ''>('')
const unpaired = ref(false)
const page = ref(1)
const size = 6
const detail = shallowRef<BenchmarkCase>()
const stats = computed(() => store.batch && !store.batch.baseline && summarize(store.batch, version.value))
const unmatched = computed(() => store.batch?.cases.filter(c => c.unpaired).length ?? 0)
const incomplete = computed(() => store.batch?.cases.filter(c => c.warnings.length || c.reviews.some(r => r.warnings.length)).length)
const rows = computed(() => {
  const q = query.value.trim().toLowerCase()
  return (store.batch?.cases ?? []).filter(c => (!unpaired.value || c.unpaired) &&
    (!result.value || c.verdict === result.value) && [c.id, c.task, c.issue].some(s => s.toLowerCase().includes(q)))
})
const visible = computed(() => rows.value.slice((page.value - 1) * size, page.value * size))
const pages = computed(() => Math.max(1, Math.ceil(rows.value.length / size)))
function resetFilters() {
  query.value = result.value = ''
  unpaired.value = false
}
watch(() => store.batch, batch => {
  detail.value = undefined
  resetFilters()
  page.value = 1
  version.value = batch?.cases.some(c => c.version === 'improved') ? 'improved' : 'baseline'
}, { immediate: true })
watch([query, result, unpaired], () => { page.value = 1 })
function choose() {
  const file = input.value?.files?.[0]
  if (!file || !input.value) return
  input.value.value = ''
  void store.read(file)
}
</script>

<template>
  <div class="bench">
    <div class="spread">
      <h2><ChartNoAxesCombined :size="21" />DCA-Bench <span class="sr-only">智能体基准评测</span>
        <span class="tag" :class="{ sample: store.sample }">{{ store.sample ? '合成测试数据' : store.usingPreset ? '预置基线' : '本地只读' }}</span>
      </h2>
      <RouterLink to="/" class="text-action"><ArrowLeft :size="15" />返回工作台</RouterLink>
    </div>
    <div class="spread">
      <p v-if="store.sample" class="hint">仅供交互测试，所有案例与评分均为合成数据，不代表真实实验表现。</p>
      <p v-else-if="store.usingPreset" class="hint">B · 正式基线 · b9a03c3。预置汇总可直接查看，无需启动任务。</p>
      <p v-else class="hint">本地读取 summary.json 或 benchmark_summary.json。手动导入的文件仅在本次页面会话中保留。</p>
      <div v-if="!standalone" class="actions">
        <button v-if="store.hasPreset && !store.usingPreset" class="quiet" :disabled="store.busy" @click="store.showPreset">查看预置基线</button>
        <button v-if="store.batches.length" class="quiet" @click="store.clear">清空批次</button>
        <button class="secondary" :disabled="store.busy" @click="store.toggleSample"><FlaskConical :size="15" />
          {{ store.sample ? '返回本地批次' : '查看合成样例' }}</button>
        <input ref="input" hidden type="file" accept=".json,application/json" aria-label="本地评测文件" @change="choose">
        <button class="primary" :disabled="store.busy" @click="input?.click()"><FileJson :size="16" />读取评测文件</button>
      </div>
    </div>
    <p v-if="store.busy" role="status" class="feedback">正在读取评测批次…</p>
    <p v-else-if="store.error" role="alert" class="notice">{{ store.error }}</p>
    <div v-else-if="!store.batch" class="feedback">
      <FileJson :size="34" /><b>暂无评测批次</b>
      <p>可读取 B 的四档基线汇总或同配置的配对评测文件。无需先运行治理任务。</p>
    </div>
    <template v-else>
      <div class="meta">
        <div>
          <select v-if="!store.sample && store.batches.length > 1" v-model="store.selected" aria-label="选择评测批次">
            <option v-for="(b, i) in store.batches" :key="i" :value="i">{{ i + 1 }} · {{ b.id || '批次编号待提供' }}</option>
          </select>
          <b v-else>批次 {{ store.batch.id || '编号待提供' }}</b>
          <span>评测时间　{{ store.batch.time || '待提供' }}</span>
        </div>
        <template v-if="store.batch.baseline">
          <p>测试模型 {{ store.batch.baseline.model || '未提供' }} · 测试批次 {{ store.batch.baseline.run || '未提供' }}
            · 自动评审模型 {{ store.batch.baseline.judge || '未提供' }}</p>
          <p><template v-if="store.usingPreset">官方 Evaluator 采用多数票裁决。</template>此处展示自动评审结果，不能视为人工真值。</p>
        </template>
        <p v-else>{{ store.batch.config || '批次配置待提供' }}</p>
      </div>
      <p v-if="store.batch.rejected" class="notice">已排除 {{ store.batch.rejected }} 条缺少有效案例编号或版本的记录。</p>
      <BaselinePanel v-if="store.batch.baseline" :summary="store.batch.baseline" :preset="store.usingPreset" />
      <p v-else-if="!store.batch.cases.length" class="feedback">该批次暂无有效案例</p>
      <template v-else-if="stats">
        <div class="spread">
          <h3>批次概览</h3>
          <div class="toggle" aria-label="概览版本">
            <button v-for="(label, key) in versions" :key="key" :aria-pressed="key === version" @click="version = key">{{ label }}</button>
          </div>
        </div>
        <dl aria-label="版本统计">
          <div><dt>案例数</dt><dd>{{ stats.total }}</dd></div>
          <div><dt>实际参评</dt><dd>{{ stats.evaluated }}</dd></div>
          <div v-for="k in outcomes" :key="k"><dt>{{ k === 'pending' ? '待判定' : verdicts[k] }}</dt><dd :class="k">{{ stats.counts[k] }}</dd></div>
        </dl>
        <p class="hint">{{ versions[version] }} · 真实运行 {{ stats.live }} 条。参评含已有评审、尚无终评的案例，跳过项不计入参评。</p>
        <p v-if="stats.excluded || incomplete" class="notice">
          <span v-if="stats.excluded">此版本 {{ stats.excluded }} 条重复案例已从统计中排除。</span>
          <span v-if="incomplete">批次有 {{ incomplete }} 条记录需要核对，详见案例详情。原始判定已保留。</span>
        </p>
        <BenchmarkCharts :batch="store.batch" :version="version" @detail="detail = $event" />
        <div class="spread list-heading">
          <h3>案例明细</h3>
          <div class="toggle">
            <button :aria-pressed="!unpaired" @click="unpaired = false">全部版本 {{ store.batch.cases.length }}</button>
            <button :aria-pressed="unpaired" @click="unpaired = true">未配对 {{ unmatched }}</button>
          </div>
        </div>
        <div class="actions filters">
          <label><Search :size="16" /><input v-model="query" type="search" placeholder="搜索案例、任务编号或问题" aria-label="搜索评测案例"></label>
          <select v-model="result" aria-label="筛选评测结果">
            <option value="">全部判定</option>
            <option v-for="k in outcomes" :key="k" :value="k">{{ verdicts[k] }}</option>
          </select>
          <button class="quiet" @click="resetFilters">重置筛选</button>
        </div>
        <p v-if="!rows.length" class="feedback">没有符合条件的案例</p>
        <template v-else>
          <div class="table-wrap">
            <table aria-label="评测案例">
              <thead><tr><th>案例与版本</th><th>问题</th><th>运行来源</th><th>得分</th><th>最终判定</th><th>操作</th></tr></thead>
              <tbody><tr v-for="(c, index) in visible" :key="index">
                <td><b>{{ c.id }}</b><small>{{ versions[c.version] }} · {{ c.level ? 'L' + c.level : '等级待提供' }}</small></td>
                <td>{{ c.issue || '待提供' }}<small v-if="c.unpaired">未配对 · {{ c.unpaired }}</small></td>
                <td>{{ sources[c.source] }}</td><td>{{ display(c.score) }}</td>
                <td><span class="tag" :class="c.verdict">{{ verdicts[c.verdict] }}</span>
                  <small v-if="c.warnings.length || c.reviews.some(r => r.warnings.length)">需核对</small></td>
                <td><button class="quiet" @click="detail = c">查看详情</button></td>
              </tr></tbody>
            </table>
          </div>
          <div class="spread pager">
            <span>共 {{ rows.length }} 条版本记录</span>
            <div class="actions"><button :disabled="page === 1" @click="page--">上一页</button>
              {{ page }} / {{ pages }}<button :disabled="page === pages" @click="page++">下一页</button></div>
          </div>
        </template>
      </template>
    </template>
    <BenchmarkDrawer v-if="detail" :entry="detail" :sample="store.sample" @close="detail = undefined" />
  </div>
</template>

<style scoped>
.bench { min-width: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.sr-only { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; }
.text-action { font-size: 13px; }
.spread + .spread .actions { margin-top: 9px; }
.spread, .actions, .toggle, .meta div, label { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.spread { justify-content: space-between; }
h3 { font-size: 16px; }
.tag { display: inline-block; padding: 4px 9px; color: #295fbe; background: #eaf2ff; border-radius: 6px; font-size: 12px; font-weight: 500; }
.tag.sample, .tag.partially { color: #955010; background: #fff3dc; }
.tag.failed { color: #b22944; background: #ffedf0; }
.tag.success { color: #077561; background: #e2f8f2; }
.tag.skipped { background: #edf1f7; color: #596b87; }
.primary, .secondary { min-height: 36px; font-size: 13px; padding-inline: 13px; border-radius: 8px; }
.quiet { color: var(--blue); font-size: 13px; min-height: 32px; }
.hint, .meta, .notice, .pager { font-size: 13px; color: #60708c; line-height: 1.7; }
.hint { margin-top: 8px; }
.notice { margin-top: 12px; padding: 10px 14px; background: #fff5e2; color: #854508; border-radius: 8px; }
.meta { background: #f3f7ff; border-radius: 10px; margin: 16px 0 20px; padding: 13px 17px; }
.meta b { font-size: 15px; color: #203655; }
.meta div { gap: 6px 24px; }
.meta p { margin-top: 4px; }
.toggle { gap: 0; background: #eff3fa; padding: 3px; border-radius: 9px; }
.toggle button { padding: 7px 15px; font-size: 13px; color: #576984; border-radius: 7px; }
.toggle button[aria-pressed=true] { background: white; color: var(--blue); font-weight: 600; box-shadow: 0 1px 5px #23397017; }
dl { display: grid; grid-template-columns: repeat(7, 1fr); gap: 15px 0; margin: 18px 0 0; }
dl div { border-left: 1px solid var(--line); padding-inline: clamp(8px, 1.5vw, 25px); }
dl div:first-child { padding-left: 0; border: none; }
dt { color: #61718e; font-size: 13px; }
dd { font-size: 26px; font-weight: 650; margin: 4px 0 0; }
dd.success { color: #078368; } dd.partially { color: #b76518; } dd.failed { color: #cd3957; }
.list-heading { margin: 17px 0 13px; border-top: 1px solid var(--line); padding-top: 20px; }
label, select { padding: 0 11px; min-height: 37px; color: #445977; border: 1px solid #dce4f1; background: #fff; border-radius: 8px; font: inherit; font-size: 13px; max-width: 100%; }
label { min-width: 0; width: min(100%, 320px); flex-wrap: nowrap; }
input { border: 0; flex: 1; min-width: 0; }
.table-wrap { overflow-x: auto; margin: 13px 0; }
table { border-collapse: collapse; font-size: 13px; text-align: left; width: 100%; min-width: 685px; }
th, td { padding: 11px 14px; border-bottom: 1px solid var(--line); max-width: 240px; line-height: 1.6; }
th { background: #f4f7fc; color: #526685; font-weight: 550; }
small { display: block; font-size: 12px; color: #607391; }
.pager button { color: var(--blue); min-height: 35px; }
button:disabled { color: #8191ab; opacity: .75; }
@media (max-width: 1000px) { dl { grid-template-columns: repeat(4, 1fr); } dl div:nth-child(5) { border: none; padding-left: 0; } }
@media (max-width: 640px) {
  .text-action { font-size: 12px; }
  h2 { gap: 6px; font-size: 16px; }
  .actions { gap: 7px; }
  .primary, .secondary, .toggle button { padding-inline: 9px; }
  dt { font-size: 12px; }
  dd { font-size: 22px; }
  dl div { padding-inline: 5px 0; }
  table, tbody { display: block; min-width: 0; }
  thead { position: absolute; clip-path: inset(50%); width: 1px; overflow: hidden; }
  tr { display: grid; grid-template-columns: 1fr auto auto; align-items: center; padding: 12px 0; border-top: 1px solid var(--line); gap: 6px; }
  td { border: 0; padding: 0; max-width: none; }
  td:nth-child(2) { grid-row: 2; grid-column: 1 / -1; }
  td:nth-child(3) { grid-row: 3; }
  td:last-child { grid-row: 3; grid-column: 2 / -1; text-align: right; }
}
</style>

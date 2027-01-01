<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight, LocateFixed } from '@lucide/vue'
import type { FillRun, DetectorRun, ScatterPoint, FillCell } from '../types/charts'
import ChartSurface from './ChartSurface.vue'
import { display } from '../utils/numbers'
import { pointColors, splitLine } from '../utils/chartStyle'

const props = defineProps<{ runs: (FillRun | DetectorRun)[], sample?: boolean }>()
const size = ref(18)
const mobile = window.matchMedia('(max-width: 655px)')
const tablet = window.matchMedia('(max-width: 1110px)')
function resize() { size.value = mobile.matches ? 5 : tablet.matches ? 10 : 18 }
resize()
for (const query of [mobile, tablet]) query.addEventListener('change', resize)
onBeforeUnmount(() => {
  for (const query of [mobile, tablet]) query.removeEventListener('change', resize)
})

const runIndex = ref(0)
const selected = ref(0)
const filtered = ref(false)
const run = computed(() => props.runs[runIndex.value])
const heat = computed(() => 'cells' in run.value)
const checks = computed(() => 'points' in run.value ? run.value.checks : undefined)
const heading = computed(() => heat.value ? '补全前后热力图' : '异常检测散点图')
const rows = computed(() => {
  const data = run.value
  return 'cells' in data ? data.cells : data.points
})
function special(item: FillCell | ScatterPoint) {
  return 'before' in item ? item.before === null || item.masked : !!item.priority || !!item.missingFields || item.flagged === true
}
const marked = computed(() => rows.value.filter(special))
const shown = computed(() => filtered.value ? marked.value : rows.value)
const page = computed(() => Math.floor(selected.value / size.value))
const start = computed(() => page.value * size.value)
const visible = computed(() => shown.value.slice(start.value, start.value + size.value))
const active = computed(() => shown.value[selected.value])
const current = computed(() => selected.value - start.value)
const threshold = computed(() => 'points' in run.value ? run.value.threshold : undefined)
const hasNormal = computed(() => 'points' in run.value && run.value.points.some(p => p.value != null && p.flagged === false))
const hasUnknown = computed(() => 'points' in run.value && run.value.points.some(p => p.value != null && p.flagged == null))
const measure = computed(() => 'points' in run.value ? run.value.axis : '')
const unit = computed(() => measure.value === '异常分数' ? '' : run.value.unit)
const label = (item: FillCell | ScatterPoint) => (props.sample ? '第 ' + item.id + ' 行' : 'row_id ' + item.id)
function selector(item: FillRun | DetectorRun, index: number) {
  const list = 'cells' in item ? item.cells : item.points
  const rate = 'cells' in item && item.rate != null ? '遮蔽率 ' + Number((item.rate * 100).toFixed(2)) + '%' : ''
  return [item.method, item.field, rate, list[0]?.file, 'points' in item ? item.axis : ''].filter(Boolean).join(' · ') || '方案 ' + (index + 1)
}
const focusFirst = () => { selected.value = Math.max(0, shown.value.findIndex(special)) }
watch(() => props.runs, () => { runIndex.value = 0; filtered.value = false; focusFirst() })
watch(runIndex, () => { filtered.value = false; focusFirst() })
watch(filtered, focusFirst)
focusFirst()
function pick(i: number) {
  const index = start.value + i % visible.value.length
  if (index < shown.value.length) selected.value = index
}

function cellText(value: number | null, masked = false) {
  return value === null ? masked ? '已遮蔽' : '缺失' : display(value) + (unit.value ? ' ' + unit.value : '')
}
function detail(item: FillCell | ScatterPoint) {
  if ('before' in item) return '补全前 ' + cellText(item.before, item.masked) + ' → 补全后 ' + cellText(item.after)
  const flag = item.priority === 'high' ? (checks.value?.split ? '预测异常' : '优先核查')
    : item.priority === 'review' ? (checks.value?.split ? '普通复核' : '普通核查') : item.missingFields ? '仅缺失'
    : item.flagged === true ? '疑似异常' : item.flagged === false ? '未标记异常' : '未提供标记'
  const observed = item.observed == null ? '' : ' · 观测值 ' + display(item.observed) + ' ' + run.value.unit
  return measure.value + ' ' + cellText(item.value) + observed + (item.value == null ? '' : ' · ' + flag)
    + (item.missingFields ? ' · 缺失字段 ' + item.missingFields.join('、') : '')
}
const description = computed(() => [heading.value, selector(run.value, runIndex.value),
  ...visible.value.map(item => label(item) + ' ' + detail(item))].join('，'))
const extent = computed(() => {
  let min = Infinity, max = -Infinity
  for (const item of rows.value) {
    const values = 'before' in item ? [item.before, item.after] : [item.value]
    for (const n of values) if (n != null) { min = Math.min(min, n); max = Math.max(max, n) }
  }
  return { min, max }
})
const palette = ['#e0f3ff', '#85c9fb', '#4386ec', '#2454bc']
const xAxis = computed(() => ({
  type: 'category', data: visible.value.map((_, i) => String(i)), axisTick: { show: false },
  axisLine: { lineStyle: { color: '#dfe7f3' } },
  axisLabel: { hideOverlap: true, width: mobile.matches ? 34 : 53, overflow: 'truncate', color: '#566987',
    formatter: (_: string, i: number) => visible.value[i]?.id ?? '' },
}))
const tooltip = computed(() => ({
  formatter: ({ dataIndex }: { dataIndex: number }) => {
    const item = visible.value[dataIndex % visible.value.length]
    return label(item) + '\n' + detail(item)
  },
}))
const heatOption = computed(() => {
  const { min, max } = extent.value
  const cells = visible.value.filter((item): item is FillCell => 'before' in item)
  const normal = (n: number | null) => n == null ? -1 : max === min ? 0.5 : (n - min) / (max - min)
  return {
    grid: { top: 6, bottom: 30, left: 54, right: 8 }, tooltip: tooltip.value, xAxis: xAxis.value,
    yAxis: { type: 'category', inverse: true, data: ['补全前', '补全后'], axisLine: { show: false }, axisTick: { show: false } },
    visualMap: { show: false, dimension: 2, min: 0, max: 1, range: [0, 1], inRange: { color: palette }, outOfRange: { color: ['#ffedd6'] } },
    series: [{ type: 'heatmap', progressive: 0, emphasis: { itemStyle: { borderColor: '#173b86' } },
      data: (['before', 'after'] as const).flatMap((key, y) => cells.map((item, i) => {
        const n = item[key]
        const v = normal(n)
        return {
          value: [i, y, v],
          label: { show: n === null, formatter: item.masked && y === 0 ? '遮' : '缺', color: '#995209' },
          itemStyle: { color: n == null ? '#ffedd6' : undefined, borderWidth: 2, borderColor: i === current.value ? '#183862' : '#fff' },
        }
      })),
    }],
  }
})
const scatterOption = computed(() => {
  const points = visible.value.filter((item): item is ScatterPoint => 'value' in item)
  return {
    grid: { top: 36, bottom: 36, left: 53, right: 12 }, tooltip: tooltip.value, xAxis: xAxis.value,
    yAxis: { type: 'value', name: [measure.value, unit.value].filter(Boolean).join(' / '),
      axisLabel: { hideOverlap: true, width: 47, overflow: 'truncate' },
      splitLine },
    series: [{ type: 'scatter',
      markLine: threshold.value == null ? undefined : { silent: true, symbol: 'none', label: { show: false },
        lineStyle: { color: pointColors.review, type: 'dashed' }, data: [{ yAxis: threshold.value }] },
      data: points.map((item, i) => ({
        value: [i, item.value], symbol: item.flagged ? 'diamond' : 'circle',
        symbolSize: item.flagged ? 16 : 11, itemStyle: {
          color: item.priority === 'review' ? pointColors.review
            : item.flagged ? pointColors.flagged : item.missingFields ? pointColors.missing
              : item.flagged === false ? pointColors.normal : pointColors.unknown,
          opacity: 1, borderWidth: i === current.value ? 2 : 0, borderColor: '#17345f' },
      })),
    }],
  }
})
</script>

<template>
  <section class="plot-block">
    <div class="toolbar">
      <h3>{{ heading }}</h3>
      <select v-if="runs.length > 1" v-model="runIndex" class="filter" :aria-label="heat ? '补全方案' : '检测方案'">
        <option v-for="(entry, i) in runs" :key="i" :value="i">{{ selector(entry, i) }}</option>
      </select>
      <span v-else class="note">{{ selector(run, runIndex) }}</span>
    </div>
    <div class="legend">
      <template v-if="heat">
        <span><i class="empty"></i>缺失 / 遮蔽</span>
        <span v-if="Number.isFinite(extent.min)">{{ display(extent.min) }} <i class="gradient"></i> {{ display(extent.max) }} {{ unit }}</span>
      </template>
      <template v-else-if="checks?.split">
        <span>共 {{ checks.total }} 行</span>
        <span><i class="diamond"></i>预测异常 {{ checks.high }} 行</span>
        <span><i class="dot ordinary"></i>普通复核 {{ checks.ordinary }} 行</span>
        <span><i class="dot missing"></i>仅缺失 {{ checks.split.missingOnly }} 行</span>
        <span><i class="dot"></i>未标记 {{ checks.split.unflagged }} 行</span>
      </template>
      <template v-else-if="checks">
        <span>共 {{ checks.total }} 行，待核查 {{ checks.review }} 行</span>
        <span><i class="diamond"></i>优先核查 {{ checks.high }} 行</span>
        <span><i class="dot ordinary"></i>普通核查 {{ checks.ordinary }} 行</span>
        <span v-if="checks.total > checks.review"><i class="dot"></i>未标记</span>
      </template>
      <span v-else-if="checks === null">核查明细与汇总未能对应，暂不展示分级统计。</span>
      <template v-else>
        <span v-if="hasNormal"><i class="dot"></i>未标记异常</span>
        <span v-if="marked.length"><i class="diamond"></i>疑似异常 {{ marked.length }} 条</span>
        <span v-if="hasUnknown"><i class="dot unknown"></i>未提供标记</span>
        <span v-if="threshold != null"><i class="threshold"></i>阈值 {{ display(threshold) }}</span>
      </template>
      <label v-if="marked.length && checks !== null"><input v-model="filtered" type="checkbox">{{ heat ? '只看缺失或遮蔽' : checks?.split ? '只看问题行' : checks ? '只看待核查' : '只看疑似异常' }}</label>
    </div>
    <ChartSurface v-if="shown.length" :option="heat ? heatOption : scatterOption" :label="description"
      :class="heat ? 'matrix' : 'chart scatter'" @select="pick" />
    <div v-if="shown.length" class="readout">
      <div v-if="active" class="identity" aria-live="polite">
        <LocateFixed :size="16" /><strong>{{ label(active) }}</strong><span>{{ detail(active) }}</span>
        <slot :row="active" :run="run" />
      </div>
      <div class="controls">
        <button class="icon-button" aria-label="上一条数据" :disabled="selected === 0" @click="selected--"><ChevronLeft :size="17" /></button>
        <select v-model="selected" class="filter" :aria-label="heat ? '选择补全记录' : '选择检测记录'">
          <option v-for="(item, i) in visible" :key="start + i" :value="start + i">{{ label(item) }}</option>
        </select>
        <button class="icon-button" aria-label="下一条数据" :disabled="selected + 1 >= shown.length" @click="selected++"><ChevronRight :size="17" /></button>
      </div>
    </div>
    <div v-if="shown.length" class="range">
      <span>横轴为{{ sample ? '样例行号' : '原行标识' }} · 显示 {{ start + 1 }}–{{ start + visible.length }} / {{ shown.length }} 条</span>
      <template v-if="shown.length > size">
        <button class="inline-link" :disabled="!page" @click="selected = start - size">上一组</button>
        <button class="inline-link" :disabled="start + size >= shown.length" @click="selected = start + size">下一组</button>
      </template>
    </div>
    <slot name="note" :run="run" />
  </section>
</template>

<style scoped>
.plot-block { min-width: 0; overflow-wrap: anywhere; }
.toolbar .filter { max-width: 100%; text-overflow: ellipsis; }
.legend, .legend span, label, .readout, .identity, .controls, .range { display: flex; align-items: center; gap: 8px; }
.legend, .range { flex-wrap: wrap; color: #586c8b; font-size: 13px; gap: 10px 20px; }
.legend { margin-bottom: 13px; }
label { margin-left: auto; cursor: pointer; }
input { margin: 0; width: 15px; height: 15px; accent-color: var(--blue); }
i { width: 10px; height: 10px; flex: none; }
.empty { background: #ffedd6; border: 1px solid #efb46a; border-radius: 2px; }
.gradient { width: 72px; border-radius: 3px; background: linear-gradient(90deg,#e0f3ff,#85c9fb,#4386ec,#2454bc); }
.dot { background: v-bind('pointColors.normal'); border-radius: 50%; }
.unknown { background: v-bind('pointColors.unknown'); }
.ordinary { background: v-bind('pointColors.review'); }
.missing { background: v-bind('pointColors.missing'); }
.diamond { background: v-bind('pointColors.flagged'); transform: rotate(45deg); }
.threshold { width: 16px; height: 0; border-top: 2px dashed v-bind('pointColors.review'); }
.matrix { height: 148px; }
.readout { flex-wrap: wrap; justify-content: space-between; background: #f4f8ff; padding: 11px 13px; border-radius: 9px; margin-top: 8px; }
.identity { min-width: 0; flex-wrap: wrap; gap: 6px 12px; color: #3e5477; line-height: 1.6; }
.identity svg { color: var(--blue); }
.controls { gap: 2px; min-width: 0; }
.controls .filter { padding: 5px 8px; max-width: 180px; min-width: 0; text-overflow: ellipsis; }
.controls button { flex: none; }
.range { margin-top: 10px; font-size: 12px; }
.range span { margin-right: auto; }
button:disabled { opacity: .4; }
@media(max-width: 655px) {
  label { margin-left: 0; }
  .legend { gap: 10px 12px; }
  .controls { width: 100%; justify-content: space-between; }
  .identity span { flex-basis: 100%; }
  .readout { padding: 10px; }
  .controls .filter { font-size: 12px; }
}
</style>

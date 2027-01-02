<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Activity } from '@lucide/vue'
import { amount } from '../utils/anomalyAnalysis'
import type { RowContext } from '../utils/anomalyContext'

const props = defineProps<{ context: RowContext }>()
const series = computed(() => props.context.trend?.points ?? [])
const center = computed(() => series.value.findIndex(p => p.current))
const distribution = computed(() => props.context.distribution)
const radius = ref(series.value.some((p,i) => !p.current && p.value != null && Math.abs(i - center.value) <= 5) ? 5 : 10)
const cursor = ref<number>()
const bucket = ref<number>()
watch(() => props.context, () => { cursor.value = bucket.value = undefined })
watch(radius, () => { cursor.value = undefined })

function position(value: number, min: number, max: number) {
  if (min === max) return 50
  // Halve extreme values before subtracting to avoid overflowing the axis.
  const k = Number.isFinite(max - min) ? 1 : 0.5
  return Math.max(0, Math.min(100, (value*k - min*k) / (max*k - min*k) * 100))
}

const windowed = computed(() => {
  const points = series.value.slice(Math.max(0, center.value - radius.value), center.value + radius.value + 1)
  const values = points.flatMap(p => p.value == null ? [] : [p.value])
  const min = Math.min(...values), max = Math.max(...values)
  let path = ''
  const dots = points.map((p, i) => {
    const x = position(i, 0, points.length - 1)
    const y = p.value == null ? 50 : 100 - position(p.value, min, max)
    if (p.value != null) path += (points[i-1]?.value == null ? 'M' : 'L') + x + ' ' + y
    const label = p.label + ' · ' + (p.value == null ? '无数值' : amount(p.value))
    return { ...p, x, y, label, detail:p.value == null ? label : p.label + ' · ' + p.value }
  })
  return { dots, path, min, max, current: dots.findIndex(p => p.current) }
})
const inspected = computed(() => windowed.value.dots[cursor.value ?? windowed.value.current])
const histogram = computed(() => {
  const d = distribution.value
  if (!d?.histogram) return
  const { bins, current, less, equal } = d.histogram
  const peak = Math.max(1, ...bins)
  const edge = (i: number) => amount(d.min * (1 - i / bins.length) + d.max * (i / bins.length))
  const bars = bins.map((count, i) => ({
    count, height: count / peak * 100 + '%',
    label: (d.min === d.max ? amount(d.min) : '[' + edge(i) + ', ' + edge(i+1) + (i === bins.length - 1 ? ']' : ')')) + ' · ' + count + ' 条',
  }))
  return { bars, current, less, equal, greater: d.count - less - equal }
})
const at = (v: number) => position(v, distribution.value!.min, distribution.value!.max) + '%'
const location = computed(() => {
  const d = distribution.value
  if (!d || d.histogram || d.q1 == null || d.q3 == null || d.median == null) return ''
  if (d.actual <= d.min) return '位于最小值处'
  if (d.actual >= d.max) return '位于最大值处'
  if (d.actual < d.q1) return '低于 Q1'
  if (d.actual > d.q3) return '高于 Q3'
  if (d.actual === d.median) return '位于中位数处'
  return d.actual < d.median ? '介于 Q1 和中位数之间' : '介于中位数和 Q3 之间'
})
function hover(event: PointerEvent, count: number, bins = false) {
  const { left, width } = (event.currentTarget as Element).getBoundingClientRect()
  const ratio = (event.clientX - left) / width
  return Math.max(0, Math.min(count - 1, bins ? Math.floor(ratio * count) : Math.round(ratio * (count - 1))))
}
</script>

<template>
  <section class="context" role="region" aria-label="记录上下文">
    <div class="heading">
      <h4><Activity :size="17" />记录上下文<span v-if="context.field"> · {{ context.field }}</span></h4>
      <div v-if="context.trend || distribution" class="legend">
        <span><i class="marker current" />当前记录</span>
        <span v-if="windowed.dots.some(p => p.flagged && !p.current)"><i class="marker flagged" />其他标记</span>
        <span v-if="windowed.dots.some(p => p.value == null)"><i class="marker gap" />无数值</span>
      </div>
    </div>
    <div class="panels">
      <div v-if="context.trend && inspected" class="panel" role="group" aria-label="相邻记录趋势">
        <div class="line">
          <h5>相邻记录趋势</h5>
          <div v-if="center > 5 || series.length - center > 6" class="range">
            <button v-for="n in [5,10]" :key="n" type="button" :aria-pressed="radius === n"
              :title="'前后各最多 ' + n + ' 条'" @click="radius = n">±{{ n }}</button>
          </div>
        </div>
        <div class="line">
          <span>{{ context.trend.metric }}</span>
          <strong :class="{ hot: inspected.current }" :title="inspected.detail">{{ inspected.label }}</strong>
        </div>
        <div class="trend">
          <div class="scale" :class="{ constant: windowed.max === windowed.min }" v-if="Number.isFinite(windowed.max)">
            <span>{{ amount(windowed.max) }}</span>
            <span v-if="windowed.max !== windowed.min">{{ amount(windowed.min) }}</span>
          </div>
          <div class="plot grid">
            <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none">
              <path :d="windowed.path" fill="none" stroke="#4079d9" stroke-width="2" vector-effect="non-scaling-stroke" />
            </svg>
            <span v-for="(point,i) in windowed.dots" :key="point.id" class="point"
              :style="{left:point.x+'%', top:point.y+'%'}" :data-id="point.id" :data-value="point.value"
              :data-current="point.current || undefined" :aria-label="point.label" :title="point.detail">
              <i class="marker" :class="{ current:point.current, flagged:point.flagged && !point.current, gap:point.value == null, focused:i === cursor }" />
            </span>
            <input type="range" aria-label="查看相邻记录数值" :min="0" :max="windowed.dots.length - 1"
              :value="cursor ?? windowed.current" :aria-valuetext="inspected.label" :title="inspected.detail"
              @pointermove="cursor = hover($event, windowed.dots.length)" @input="cursor = ($event.target as HTMLInputElement).valueAsNumber"
              @pointerleave="cursor = undefined" @blur="cursor = undefined">
          </div>
          <div class="axis line"><span>{{ windowed.dots[0].id }}</span><span>{{ windowed.dots.at(-1)?.id }}</span></div>
        </div>
        <p>{{ context.trend.source }} · {{ windowed.dots.length }} 条记录</p>
      </div>

      <div v-if="distribution" class="panel" role="group" aria-label="同字段分布">
        <div class="line"><h5>同字段分布</h5><span>{{ distribution.count }} 个有效值</span></div>
        <div class="line">
          <span>{{ histogram ? '直方图' : '画像统计' }}</span>
          <strong class="hot" :title="String(distribution.actual)">当前值 {{ amount(distribution.actual) }}</strong>
        </div>
        <div class="plot distribution" :class="{grid:histogram}">
          <template v-if="histogram">
            <div v-for="(bar,i) in histogram.bars" :key="i" class="bar" :data-count="bar.count"
              :class="{ selected: histogram.current === i, hovered:bucket === i }" :title="bar.label">
              <i v-if="bar.count" :style="{height:bar.height}" />
            </div>
            <input type="range" aria-label="查看分组数量" :min="0" :max="histogram.bars.length - 1"
              :value="bucket ?? histogram.current" :aria-valuetext="histogram.bars[bucket ?? histogram.current].label"
              :title="histogram.bars[bucket ?? histogram.current].label"
              @pointermove="bucket = hover($event,histogram.bars.length,true)" @input="bucket = ($event.target as HTMLInputElement).valueAsNumber"
              @pointerleave="bucket = undefined" @blur="bucket = undefined">
          </template>
          <template v-else>
            <i class="whisker" />
            <i v-if="distribution.q1 != null && distribution.q3 != null" class="box"
              :style="{left:at(distribution.q1),right:'calc(100% - ' + at(distribution.q3) + ')'}" />
            <i v-if="distribution.median != null" class="median" :style="{left:at(distribution.median)}" />
          </template>
          <span class="guide" data-current="true" :data-value="distribution.actual" :style="{left:at(distribution.actual)}">
            <i class="marker current" />
          </span>
        </div>
        <div class="axis line" :class="{single:distribution.min === distribution.max}">
          <span>{{ amount(distribution.min) }}</span>
          <span v-if="distribution.max !== distribution.min">{{ amount(distribution.max) }}</span>
        </div>
        <p v-if="histogram">{{ bucket == null ? '较低 ' + histogram.less + ' · 相同 ' + histogram.equal + ' · 较高 ' + histogram.greater : histogram.bars[bucket].label }}</p>
        <p v-else class="quartiles">
          <span v-if="distribution.q1 != null">Q1 {{ amount(distribution.q1) }}</span>
          <span v-if="distribution.median != null">中位数 {{ amount(distribution.median) }}</span>
          <span v-if="distribution.q3 != null">Q3 {{ amount(distribution.q3) }}</span>
        </p>
        <p>{{ distribution.source }}<template v-if="location"> · {{ location }}</template></p>
      </div>
    </div>
    <p v-if="context.trendNote || context.distributionNote" class="notes">{{ [context.trendNote, context.distributionNote].filter(Boolean).join(' ') }}</p>
  </section>
</template>

<style scoped>
.context {margin-top:18px;color:#526988;font-size:12px;line-height:1.55;font-variant-numeric:tabular-nums}
.heading,.line,.legend,.legend span,h4,.quartiles {display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.heading,.line {justify-content:space-between}
.heading {margin-bottom:10px}
h4,h5 {color:#193553;font-size:15px;margin:0}
h4 svg {color:var(--blue)}
h4 span {font-weight:500;color:#496689}
h5 {font-size:14px}
.legend {gap:12px;padding-inline:4px}
.panels {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(285px,100%),1fr));gap:12px}
.panel {min-width:0;border:1px solid #dce7f7;border-radius:12px;padding:12px 14px}
.line {min-height:25px}
strong {font-size:13px;color:#1c4f9b}
.hot {color:#b84216}
.range {display:flex;gap:2px}
.range button {padding:3px 9px;background:#f1f5fb;color:#435c82;border-radius:5px}
.range button[aria-pressed=true] {color:#fff;background:#255fc7}
.trend {display:grid;grid-template-columns:auto minmax(0,1fr);column-gap:12px;margin:18px 8px 0 0}
.trend .plot,.trend .axis {grid-column:2}
.scale {display:flex;flex-direction:column;justify-content:space-between;margin:-8px 0;max-width:74px;text-align:right}
.constant,.single {justify-content:center}
.plot {height:78px;position:relative}
.grid {background:linear-gradient(#edf2fa,#edf2fa) center/100% 1px no-repeat;border-block:1px solid #e2eaf6}
.plot svg {width:100%;height:100%;overflow:visible}
.plot input {position:absolute;inset:0;opacity:0;margin:0;width:100%;height:100%;cursor:crosshair;z-index:3}
.plot:has(input:focus-visible) {outline:2px solid #88adf5;outline-offset:6px}
.point {position:absolute;transform:translate(-50%,-50%)}
.point[data-current] {z-index:2}
.marker {display:block;background:#3470d0;width:7px;height:7px;border-radius:50%;box-shadow:0 0 0 1px white}
.flagged {background:#bd3759;border-radius:1px;transform:rotate(45deg)}
.current {width:10px;height:10px;background:#d74c17;box-shadow:0 0 0 2px #fff,0 0 0 5px #ec6c3445}
.focused {outline:2px solid #214f94;outline-offset:2px}
.gap {width:10px;height:3px;background:#8491a6;transform:none;border-radius:1px}
.axis {gap:8px;color:#5f728e;margin:7px 0 0;flex-wrap:nowrap}
.axis span {min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.distribution {display:flex;gap:2px;margin:18px 6px 0}
.bar {flex:1;display:flex;align-items:end}
.bar i {display:block;border-radius:3px 3px 0 0;width:100%;min-height:2px;background:#89b2f6}
.hovered i {background:#336bc3}
.selected i {background:#f6ae85}
.guide {position:absolute;top:0;bottom:0;border-left:2px dashed #d74c17;transform:translateX(-1px)}
.guide i {margin:-4px 0 0 -6px}
.whisker,.box,.median {position:absolute;top:50%;transform:translateY(-50%)}
.whisker {inset-inline:0;height:20px;background:linear-gradient(#7498d0,#7498d0) center/100% 2px no-repeat;border-inline:2px solid #7498d0}
.box {height:31px;background:#c7deff;border:1px solid #6495dc;border-radius:3px}
.median {height:40px;width:3px;background:#294f87}
p {margin:4px 0 0}
.quartiles {gap:4px 10px}
.notes {padding:8px 12px;border-radius:8px;background:#f5f8fc;color:#536b89;margin-top:8px}
</style>

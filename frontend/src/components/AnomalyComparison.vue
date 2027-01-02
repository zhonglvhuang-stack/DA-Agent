<script setup lang="ts">
import { computed } from 'vue'
import { amount, duration, type Comparison } from '../utils/anomalyAnalysis'

const props = defineProps<{ chart: Comparison, unit?: string }>()
const track = computed(() => {
  const c = props.chart
  const low = c.type === 'range' ? c.band.lower : c.expected
  const high = c.type === 'range' ? c.band.upper : c.expected
  const min = Math.min(low, c.actual), span = Math.max(high, c.actual) - min
  const pos = (value: number) => (span ? 5 + 90 * ((value - min) / span) : 50) + '%'
  return { pos, left: pos(low), right: pos(high), actual: pos(c.actual) }
})
const interval = computed(() => {
  const c = props.chart
  if (c.type !== 'interval') return []
  const max = Math.max(c.actual, c.expected) || 1
  return [c.actual, c.expected].map(n => ({ label: duration(n), width: (n / max * 100) + '%', minutes: n }))
})
const signed = (value: number) => (value > 0 ? '+' : '') + amount(value)
</script>

<template>
  <figure>
    <figcaption>
      <strong>{{ chart.summary }}</strong>
      <span v-if="chart.type === 'range'">{{ { profile: '全表统计参考', rule: '规则返回范围', sample: '样例参考范围' }[chart.band.source] }}</span>
      <span v-else>{{ chart.type === 'interval' ? '采样周期' : '预期值对比' }}</span>
    </figcaption>
    <div v-if="chart.type === 'interval'" role="img" :aria-label="'实际间隔 ' + duration(chart.actual) + '，预期间隔 ' + duration(chart.expected)">
      <div v-for="(item,i) in interval" :key="i" class="bar">
        {{ i ? '预期' : '实际' }}
        <div><i :style="{width:item.width}" /></div>
        <b :title="item.minutes + ' 分钟'">{{ item.label }}</b>
      </div>
      <small>按分钟计算 · 实际 {{ chart.actual }}，预期 {{ chart.expected }}，相差 {{ signed(chart.delta) }} 分钟</small>
    </div>
    <template v-else>
      <div class="track" role="img" :aria-label="chart.type === 'range'
        ? '原始值 ' + chart.actual + '，参考范围 ' + chart.band.lower + ' 至 ' + chart.band.upper
        : '实际值 ' + chart.actual + '，预期值 ' + chart.expected">
        <template v-if="chart.type === 'range'">
          <i class="band" :style="{ left: track.left, right: 'calc(100% - ' + track.right + ')' }" />
          <i v-if="chart.band.median != null" class="median" :style="{left:track.pos(chart.band.median)}" :title="'中位数 ' + chart.band.median" />
        </template>
        <i v-else class="expected" :style="{left:track.left}" :title="'预期值 ' + chart.expected" />
        <i class="actual" :style="{left:track.actual}" :title="'实际值 ' + chart.actual" />
      </div>
      <div class="legend">
        <span :title="String(chart.actual)"><i class="actual" />原始值 <b>{{ amount(chart.actual) }} {{ unit }}</b></span>
        <template v-if="chart.type === 'range'">
          <span :title="chart.band.lower + ' ～ ' + chart.band.upper"><i class="band" />参考范围 <b>{{ amount(chart.band.lower) }} ～ {{ amount(chart.band.upper) }} {{ unit }}</b></span>
          <span v-if="chart.band.median != null" :title="String(chart.band.median)"><i class="median" />中位数 <b>{{ amount(chart.band.median) }}</b></span>
        </template>
        <template v-else>
          <span :title="String(chart.expected)"><i class="expected" />预期值 <b>{{ amount(chart.expected) }} {{ unit }}</b></span>
          <span :title="String(chart.delta)">差值 <b>{{ signed(chart.delta) }}</b></span>
          <span v-if="chart.relative != null" title="差值除以预期值的绝对值">相对偏差 <b>{{ signed(+chart.relative.toFixed(2)) }}%</b></span>
        </template>
      </div>
      <small v-if="chart.type === 'range' && chart.band.source === 'profile'">
        同列 {{ chart.band.count }} 个有效值 · Q1 − 1.5 × IQR 至 Q3 + 1.5 × IQR。仅供对照，检测器可能采用不同阈值。
      </small>
      <small v-if="chart.type === 'expected' && chart.expected === 0">预期值为 0，不计算相对偏差。</small>
    </template>
  </figure>
</template>

<style scoped>
figure {background:#f5f8fe;border:1px solid #dce7fa;border-radius:13px;padding:16px;margin:14px 0 0;color:#516583;font-size:13px;font-variant-numeric:tabular-nums}
figcaption,.legend,.legend span {display:flex;align-items:center;gap:6px;flex-wrap:wrap}
figcaption {justify-content:space-between}
strong {font-size:17px;color:#193966}
b {color:#193451;font-weight:600}
.track {position:relative;height:5px;margin:30px 3px 22px;border-radius:4px;background:#cdd9eb}
.track i {position:absolute;top:50%;transform:translate(-50%,-50%)}
.band {background:#9abffb;border:1px solid #6599ef;border-radius:3px;width:16px;height:12px}
.track .band {width:auto;min-width:2px;height:15px;transform:translateY(-50%)}
.median {background:#244e87;width:2px;height:15px}
.track .median {height:23px}
.actual,.expected {width:11px;height:11px;border-radius:50%;background:#ce5123}
.expected {border-radius:2px;background:#2560c3}
.track .actual,.track .expected {box-shadow:0 0 0 2px #fff,0 1px 8px #31517c60;width:14px;height:14px}
.track .expected {width:18px;height:18px}
.legend {gap:6px 18px}
small {display:block;font-size:12px;color:#566988;margin-top:12px;line-height:1.6}
.bar {display:grid;grid-template-columns:30px minmax(40px,1fr) minmax(55px,23%);gap:10px;align-items:center;margin-top:12px}
.bar div {background:#e2ebf9;border-radius:4px}
.bar i {display:block;height:11px;border-radius:4px;background:#ce5123}
.bar + .bar i {background:#316acf}
</style>
